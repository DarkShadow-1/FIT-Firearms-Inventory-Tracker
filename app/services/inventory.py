"""Firearm queries shared by screens and reports."""
from typing import Optional

from sqlalchemy import event, select
from sqlalchemy.orm import Session, lazyload, selectinload

from ..models import Accessory, Firearm


def next_record_number(db: Session) -> str:
    nums = [int(n) for n in db.scalars(select(Firearm.record_number)) if n and n.isdigit()]
    return str((max(nums) if nums else 0) + 1).zfill(3)


def sort_key_inventory(f: Firearm):
    """Workbook sort: Manufacturer, Model, Serial."""
    return (f.manufacturer_name.lower(), (f.model or "").lower(), (f.serial_number or "").lower())


def sort_key_record(f: Firearm):
    rn = f.record_number or ""
    return (int(rn) if rn.isdigit() else 10**9, rn)


def all_firearms(db: Session, *, status: str = "active") -> list[Firearm]:
    # The accessories' own link back to the firearm is already known: don't load every firearm a
    # second time through it (4.0 – 3,000 firearms loaded in a third of the time).
    stmt = select(Firearm).options(selectinload(Firearm.accessories).lazyload(Accessory.firearm))
    if status == "active":
        stmt = stmt.where(Firearm.is_sold.is_(False))
    elif status == "sold":
        stmt = stmt.where(Firearm.is_sold.is_(True))
    return list(db.scalars(stmt).unique().all())


_CACHE = "fit_all_firearms"


def firearms_once(db: Session) -> list[Firearm]:
    """Every firearm (sold too), loaded once per page view and shared by the parts of the page that
    need them – Admin's serial check, search, the Accessories page (4.0). Forgotten as soon as anything
    is saved (see the after_flush hook below)."""
    if _CACHE not in db.info:
        db.info[_CACHE] = all_firearms(db, status="all")
    return db.info[_CACHE]


def all_accessories(db: Session) -> list[Accessory]:
    """Every accessory, with its firearm: those on firearms come with the firearms (firearms_once),
    the rest in one small query – instead of loading each accessory's firearm again (4.0)."""
    from sqlalchemy.orm import lazyload
    out = [a for f in firearms_once(db) for a in f.accessories]
    out += db.scalars(select(Accessory).where(Accessory.firearm_id.is_(None))
                      .options(lazyload(Accessory.firearm))).all()
    return out


@event.listens_for(Session, "after_flush")
def _forget_cached_firearms(session, _ctx):
    session.info.pop(_CACHE, None)


def for_reports(db: Session) -> list[Firearm]:
    """Reports include only firearms that have not been sold, by record number."""
    return sorted(all_firearms(db, status="active"), key=sort_key_record)


def search(items: list[Firearm], q: Optional[str]) -> list[Firearm]:
    if not q:
        return items
    terms = q.lower().split()

    def hay(f: Firearm) -> str:
        parts = [f.record_number, f.manufacturer_name, f.model, f.serial_number,
                 f.style.name if f.style else "", f.caliber.name if f.caliber else "",
                 f.location.name if f.location else "", f.seller.name if f.seller else "",
                 f.sight_text, f.light_text, f.thread_size_name, f.notes,
                 f.accessories_text, f.unique_marks, f.optic_name, f.optic_notes, f.optic_serial,
                 f.light_name, f.light_notes, f.light_serial, f.work_text, f.prior_owners]
        return " ".join(p or "" for p in parts).lower()

    return [f for f in items if all(t in hay(f) for t in terms)]


def light_list(db: Session, *, status: str = "all") -> list:
    """Just what the jump drop-downs and Prev / Next need (id, record number, maker, model, serial,
    sold) – one quick query instead of loading every firearm with everything about it (4.0)."""
    from types import SimpleNamespace
    from ..models import Location, Manufacturer
    stmt = (select(Firearm.id, Firearm.record_number, Firearm.model, Firearm.serial_number, Firearm.is_sold,
                   Manufacturer.name, Location.name)
            .outerjoin(Manufacturer, Firearm.manufacturer_id == Manufacturer.id)
            .outerjoin(Location, Firearm.location_id == Location.id))
    if status == "active":
        stmt = stmt.where(Firearm.is_sold.is_(False))
    out = []
    for fid, rec, model, serial, sold, maker, loc in db.execute(stmt):
        maker = maker or ""
        out.append(SimpleNamespace(id=fid, record_number=rec, model=model, serial_number=serial, is_sold=bool(sold),
                                   manufacturer_name=maker, title=f"{maker} {model or ''}".strip(),
                                   location=SimpleNamespace(name=loc) if loc else None))
    return out


def jump_list(db: Session) -> list:
    return sorted(light_list(db), key=sort_key_inventory)


def mounted_accessories(db: Session) -> list[dict]:
    """Sight/scope and light/laser recorded on active firearms, shown on the Accessories page.
    They are not separate records: the firearm is the one place they are entered and edited."""
    out = []

    def row(f, slot, kind, anchor, manufacturer, model, detail):
        loc = getattr(f, f"{slot}_location") or f.location
        return {"kind": kind, "slot": slot, "anchor": anchor, "firearm": f,
                "name": getattr(f, f"{slot}_name") or kind,
                "category_id": getattr(f, f"{slot}_category_id"),
                "category": getattr(f, f"{slot}_category").name if getattr(f, f"{slot}_category") else kind,
                "manufacturer": manufacturer, "model": model,
                "serial": getattr(f, f"{slot}_serial"), "cost": getattr(f, f"{slot}_cost"),
                "location": loc, "location_id": loc.id if loc else None,
                "notes": getattr(f, f"{slot}_notes") or "", "detail": detail}

    for f in sorted((f for f in firearms_once(db) if not f.is_sold), key=sort_key_record):
        if f.optic_model_id or f.optic_serial or f.optic_cost is not None or f.optic_name:
            out.append(row(f, "optic", "Sight / Scope", "sights", f.optic_manufacturer_name, f.optic_model_name,
                           f.sight_type.name if f.sight_type else ""))
        if f.light_model_id or f.light_serial or f.light_cost is not None or f.light_name:
            out.append(row(f, "light", "Light / Laser", "light", f.light_manufacturer_name, f.light_model_name, ""))
    return out


def filter_accessories(db: Session, show: str = "all", category: str = "", firearm: str = "",
                       location: str = "", q: str = ""):
    """The Accessories page filters (Search, Show, Category, Firearm, Location).
    Returns (items, mounted, all_items, all_mounted) – used by the list, its printout and its PDF."""
    from ..models import Accessory
    from .serials import normalize
    all_items = all_accessories(db)
    all_mounted = mounted_accessories(db)
    terms = [t for t in (q or "").lower().split() if t]

    def matches(*values, serial=None) -> bool:
        """Every word must appear somewhere; serial numbers also match without spaces/dashes."""
        if not terms:
            return True
        hay = " ".join(str(v) for v in values if v).lower()
        ns = normalize(serial or "")
        return all(t in hay or (normalize(t) and normalize(t) in ns) for t in terms)

    def keep(cat_name: str, fa_id, loc_id) -> bool:
        if category and cat_name.lower() != category.lower():
            return False
        if firearm == "none" and fa_id is not None:
            return False
        if firearm not in ("", "none", None) and str(fa_id) != firearm:
            return False
        if location == "none" and loc_id is not None:
            return False
        if location not in ("", "none", None) and str(loc_id) != location:
            return False
        return True

    items = [a for a in all_items if show in ("all", "separate")
             and keep(a.category_name or "(no category)", a.firearm_id,
                      a.effective_location.id if a.effective_location else None)
             and matches(a.name, a.category_name, a.manufacturer, a.model, a.serial_number, a.notes,
                         a.effective_location.name if a.effective_location else "",
                         f"{a.firearm.title} {a.firearm.record_number}" if a.firearm else "", serial=a.serial_number)]
    mounted = [m for m in all_mounted if show in ("all", "mounted")
               and keep(m["category"], m["firearm"].id, m["location_id"])
               and matches(m["name"], m["category"], m["manufacturer"], m["model"], m["serial"], m["detail"],
                           m["notes"], m["location"].name if m["location"] else "",
                           f"{m['firearm'].title} {m['firearm'].record_number}", serial=m["serial"])]
    return items, mounted, all_items, all_mounted


def accessories_filter_label(db: Session, show: str = "all", category: str = "", firearm: str = "",
                             location: str = "", q: str = "") -> str:
    """'Holster · Glock 19 (004) · Gun Safe · “pmag”' – what a filtered report contains."""
    from ..models import Firearm, Location
    bits = []
    if show == "separate":
        bits.append("Separate accessories")
    elif show == "mounted":
        bits.append("Sights & lights on firearms")
    if category:
        bits.append(category)
    if firearm == "none":
        bits.append("Not assigned to a firearm")
    elif firearm:
        f = db.get(Firearm, int(firearm)) if str(firearm).isdigit() else None
        bits.append(f"{f.title} ({f.record_number})" if f else "")
    if location == "none":
        bits.append("No location")
    elif location:
        loc = db.get(Location, int(location)) if str(location).isdigit() else None
        bits.append(loc.name if loc else "")
    if q:
        bits.append(f"search “{q.strip()}”")
    return " · ".join(b for b in bits if b)


def accessories_report(db: Session, category: Optional[str] = None, show: str = "all", firearm: str = "",
                       location: str = "", q: str = "") -> list[dict]:
    """Accessories (separate ones and those on active firearms) as report rows, with the same filters as
    the Accessories page, sorted by category then name."""
    items, mounted, _, _ = filter_accessories(db, show, category or "", firearm, location, q)
    rows = []
    for a in items:
        loc = a.effective_location
        rows.append({"category": a.category_name or "(no category)", "name": a.name,
                     "manufacturer": a.manufacturer or "", "model": a.model or "",
                     "serial": a.serial_number or "", "qty": a.qty, "each": a.cost, "cost": a.line_cost,
                     "firearm": f"{a.firearm.title} ({a.firearm.record_number})" if a.firearm else "",
                     "location": loc.name if loc else "", "notes": a.notes or "", "source": "Separate"})
    for m in mounted:
        f = m["firearm"]
        rows.append({"category": m["category"], "name": m["name"],
                     "manufacturer": m["manufacturer"], "model": m["model"],
                     "serial": m["serial"] or "", "qty": 1, "each": m["cost"], "cost": m["cost"],
                     "notes": " · ".join(x for x in (m["detail"], m["notes"]) if x),
                     "firearm": f"{f.title} ({f.record_number})",
                     "location": m["location"].name if m["location"] else "", "source": "On firearm"})
    rows.sort(key=lambda r: (r["category"].lower(), r["name"].lower(), r["firearm"].lower()))
    return rows


def accessory_report_categories(db: Session) -> list[str]:
    return sorted({r["category"] for r in accessories_report(db)}, key=str.lower)


# ---- valuation (4.7): the dashboard's cost panel and report 16 ------------------------------
def _has_slot(f: Firearm, slot: str) -> bool:
    return bool(getattr(f, f"{slot}_model_id") or getattr(f, f"{slot}_serial") or getattr(f, f"{slot}_name")
                or getattr(f, f"{slot}_cost") is not None)


def valuation(db: Session, active: Optional[list] = None) -> dict:
    """What was paid, by category: active (not sold) firearms with their sights / scopes, lights /
    lasers, linked accessories and work performed, plus the accessories not linked to any firearm.
    Each row: label, items, cost. Items without a price count as $0."""
    from decimal import Decimal
    zero = Decimal("0")
    if active is None:
        active = all_firearms(db, status="active")
    unlinked = db.scalars(select(Accessory).where(Accessory.firearm_id.is_(None))
                          .options(lazyload(Accessory.firearm))).all()
    linked = [a for f in active for a in f.accessories]

    # 4.8: accessories whose category is marked Sight / Scope or Light / Laser count there,
    # linked to a firearm or not, instead of as linked / unlinked accessories.
    def kind(a) -> str:
        c = a.category
        return "sight" if c and c.is_sight else "light" if c and c.is_light else "other"

    def part(items, k):
        got = [a for a in items if kind(a) == k]
        return sum(a.qty for a in got), sum((a.line_cost or zero) for a in got)

    acc_sights = [part(linked, "sight"), part(unlinked, "sight")]
    acc_lights = [part(linked, "light"), part(unlinked, "light")]
    rows = [
        ("Firearms", len(active), sum((f.price_paid or zero) for f in active)),
        ("Sights / scopes", sum(1 for f in active if _has_slot(f, "optic")) + sum(n for n, _ in acc_sights),
         sum((f.optic_cost or zero) for f in active) + sum((c for _, c in acc_sights), zero)),
        ("Lights / lasers", sum(1 for f in active if _has_slot(f, "light")) + sum(n for n, _ in acc_lights),
         sum((f.light_cost or zero) for f in active) + sum((c for _, c in acc_lights), zero)),
        ("Linked accessories", *part(linked, "other")),
        ("Unlinked accessories", *part(unlinked, "other")),
        ("Work performed", sum(len(f.work_records) for f in active), sum((f.work_cost or zero) for f in active)),
    ]
    return {"rows": [{"label": lbl, "count": n, "cost": c} for lbl, n, c in rows],
            "total": sum((c for _, _, c in rows), zero)}

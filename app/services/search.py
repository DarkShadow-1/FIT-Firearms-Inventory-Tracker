"""One search across everything: firearms, sights/lights, accessories, ammo, work performed, documents."""
import re
from dataclasses import dataclass, field
from typing import Optional

from markupsafe import Markup, escape
from sqlalchemy.orm import Session

from ..models import Accessory, Ammo, Document, Firearm, WorkRecord
from . import inventory
from .serials import normalize


@dataclass
class Hit:
    title: str
    url: str
    subtitle: str = ""
    badge: str = ""
    fields: list = field(default_factory=list)      # [(label, highlighted value)]
    photo: Optional[str] = None


def _terms(q: str) -> list[str]:
    return [t for t in re.split(r"\s+", (q or "").strip().lower()) if t]


def highlight(text, terms) -> Markup:
    text = "" if text is None else str(text)
    if not terms:
        return escape(text)
    pat = re.compile("(" + "|".join(re.escape(t) for t in sorted(terms, key=len, reverse=True)) + ")", re.I)
    out, last = [], 0
    for m in pat.finditer(text):
        out.append(escape(text[last:m.start()]))
        out.append(Markup("<mark>") + escape(m.group(0)) + Markup("</mark>"))
        last = m.end()
    out.append(escape(text[last:]))
    return Markup("").join(out)


def _match(pairs: list[tuple[str, object]], terms: list[str], serial_labels=()) -> Optional[list]:
    """All terms must appear somewhere in the item. Returns the fields that matched (for display)."""
    values = [(label, "" if v is None else str(v)) for label, v in pairs]
    hay = " ".join(v for _, v in values).lower()
    norm_serials = " ".join(normalize(v) for label, v in values if label in serial_labels)
    for t in terms:
        if t in hay:
            continue
        nt = normalize(t)
        if nt and nt in norm_serials:            # serials match ignoring spaces, dashes, case
            continue
        return None
    shown = []
    for label, v in values:
        if not v:
            continue
        low = v.lower()
        if any(t in low for t in terms):
            shown.append((label, highlight(v, terms)))
        elif label in serial_labels and any(normalize(t) and normalize(t) in normalize(v) for t in terms):
            shown.append((label, Markup("<mark>") + escape(v) + Markup("</mark>")))   # matched ignoring dashes
    return shown


def search_all(db: Session, q: str, limit: int = 200, back: str = "/search") -> dict[str, list[Hit]]:
    terms = _terms(q)
    groups: dict[str, list[Hit]] = {k: [] for k in
                                    ("Firearms", "Sights & lights", "Accessories", "Ammo", "Work performed", "Documents")}
    if not terms:
        return groups
    SER = ("Serial number", "Sight/scope serial", "Light/laser serial")

    for f in sorted(inventory.firearms_once(db), key=inventory.sort_key_record):
        pairs = [("Record number", f.record_number), ("Manufacturer", f.manufacturer_name), ("Model", f.model),
                 ("Serial number", f.serial_number), ("Style", f.style.name if f.style else ""),
                 ("Caliber", f.caliber.name if f.caliber else ""), ("Location", f.location.name if f.location else ""),
                 ("Finish", f.finish.name if f.finish else ""), ("Action", f.action.name if f.action else ""),
                 ("Purchased from", f.seller.name if f.seller else ""), ("City / State", f.city_state),
                 ("Sight / scope", f.sight_text), ("Sight/scope serial", f.optic_serial),
                 ("Light / laser", f.light_text), ("Light/laser serial", f.light_serial),
                 ("Accessories", f.accessories_text), ("Notes", f.notes), ("Unique marks", f.unique_marks),
                 ("Prior owners", f.prior_owners), ("Condition", f.condition_grade),
                 ("Sold to", f.sold_to if f.is_sold else "")]
        m = _match(pairs, terms, SER)
        if m is not None:
            ph = f.datasheet_photos()[0] or (f.photos[0] if f.photos else None)
            groups["Firearms"].append(Hit(
                title=f"{f.record_number} · {f.title}", url=f"/firearms/{f.id}",
                subtitle=" · ".join(x for x in (f.caliber.name if f.caliber else "", f.location.name if f.location else "") if x),
                badge="sold" if f.is_sold else "", fields=m, photo=ph.thumb_path if ph else None))

    for mt in inventory.mounted_accessories(db):
        fa = mt["firearm"]
        pairs = [("Name", mt["name"]), ("Category", mt["category"]), ("Manufacturer", mt["manufacturer"]),
                 ("Model", mt["model"]), ("Serial number", mt["serial"]), ("Type", mt["detail"]),
                 ("Location", mt["location"].name if mt["location"] else ""), ("Notes", mt["notes"]),
                 ("On firearm", f"{fa.title} ({fa.record_number})")]
        m = _match(pairs, terms, SER)
        if m is not None:
            groups["Sights & lights"].append(Hit(
                title=f"{mt['name']} – {mt['manufacturer'] or ''} {mt['model'] or ''}".strip(" –"),
                url=f"/accessories/mounted/{fa.id}/{mt['slot']}/edit?back={back}", subtitle=f"On {fa.title} ({fa.record_number})",
                fields=m))

    for a in sorted(inventory.all_accessories(db), key=lambda a: a.name.lower()):
        loc = a.effective_location
        pairs = [("Name", a.name), ("Category", a.category_name), ("Manufacturer", a.manufacturer), ("Model", a.model),
                 ("Serial number", a.serial_number), ("Location", loc.name if loc else ""), ("Notes", a.notes),
                 ("Firearm", f"{a.firearm.title} ({a.firearm.record_number})" if a.firearm else "")]
        m = _match(pairs, terms, SER)
        if m is not None:
            groups["Accessories"].append(Hit(
                title=a.name + (f" × {a.qty}" if a.qty > 1 else ""), url=f"/accessories/{a.id}/edit?back={back}",
                subtitle=" · ".join(x for x in (a.manufacturer or "", a.model or "",
                                                (a.firearm.title if a.firearm else "")) if x), fields=m))

    for am in db.query(Ammo).all():
        pairs = [("Caliber", am.caliber.name if am.caliber else ""), ("Brand", am.brand), ("Load", am.load),
                 ("Location", am.location.name if am.location else ""), ("Notes", am.notes)]
        m = _match(pairs, terms)
        if m is not None:
            groups["Ammo"].append(Hit(
                title=" ".join(x for x in (am.caliber.name if am.caliber else "", am.brand or "", am.load or "") if x) or "Ammo",
                url=f"/ammo#ammo-{am.id}", subtitle=f"{am.quantity or 0:,} rounds", fields=m))

    for w in db.query(WorkRecord).all():
        f = w.firearm
        pairs = [("Company", w.company), ("Work performed", w.work),
                 ("Date", w.date_done.strftime("%m/%d/%Y") if w.date_done else ""),
                 ("Firearm", f"{f.title} ({f.record_number})")]
        m = _match(pairs, terms)
        if m is not None:
            groups["Work performed"].append(Hit(
                title=w.work or w.company or "Work performed", url=f"/firearms/{f.id}#work",
                subtitle=" · ".join(x for x in (f"{f.title} ({f.record_number})", w.company or "",
                                                w.date_done.strftime("%m/%d/%Y") if w.date_done else "") if x),
                fields=m))

    for d in db.query(Document).all():
        f = d.firearm
        m = _match([("File", d.original_name), ("Type", d.kind),
                    ("Firearm", f"{f.title} ({f.record_number})" if f else "")], terms)
        if m is not None:
            groups["Documents"].append(Hit(title=d.original_name, url=f"/documents/{d.id}",
                                           subtitle=f"{d.kind} · {f.title}" if f else d.kind, fields=m))

    for k in groups:
        groups[k] = groups[k][:limit]
    return groups

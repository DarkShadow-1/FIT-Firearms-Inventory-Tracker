"""Import firearms from a spreadsheet (Firearms_List + Index_List(s) worksheets)."""
import difflib
import warnings
import json
import secrets
import shutil
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Optional

from openpyxl import load_workbook
from sqlalchemy.orm import Session

from ..config import settings
from ..lookups import KINDS, clean, get_or_create, ordered
from ..models import Firearm, LightModel, OpticManufacturer, OpticModel, Seller, ThreadSize
from ..web import to_money
from . import media

# Index_Lists header -> lookup slug
LIST_HEADERS = {
    "Type": "styles", "Manufacturer": "manufacturers", "Finish": "finishes",
    "Caliber/Gauge": "calibers", "Action": "actions", "Grip/Stock Material": "grip-materials",
    "Location": "locations", "Sights": "sight-types",
    "Sight/Scope Manufacturer": "optic-manufacturers",
    "Thread Size": "thread-sizes",
    "Threaded Barrel Size and Thread": "thread-sizes",
    "Light/Laser Manufacturer": "light-manufacturers",
}
# Column names that mean the same thing (spreadsheet name -> name used below)
HEADER_ALIASES = {"Thread Size": "Threaded Barrel Size and Thread"}
THREAD_DESC_HEADER = "Common Calibers / Platforms"
# Firearms_List header -> (lookup slug, Firearm attribute)
ROW_LOOKUPS = {
    "Style": ("styles", "style_id"),
    "Manufacturer": ("manufacturers", "manufacturer_id"),
    "Finish": ("finishes", "finish_id"),
    "Caliber/Gauge": ("calibers", "caliber_id"),
    "Action": ("actions", "action_id"),
    "Grip/Stock Material": ("grip-materials", "grip_material_id"),
    "Location": ("locations", "location_id"),
    "Purchased From": ("sellers", "seller_id"),
    "Sights": ("sight-types", "sight_type_id"),
    "Sight/Scope Manufacturer": ("optic-manufacturers", None),
    # optional columns (newer spreadsheets)
    "Threaded Barrel Size and Thread": ("thread-sizes", "thread_size_id"),
    "Light/Laser Manufacturer": ("light-manufacturers", None),
}
YES_NO_COLUMNS = {"Ported": "ported", "Compensated": "compensated",
                  "Threaded Barrel": "threaded_barrel"}


def _yesno(v: Any) -> Optional[bool]:
    t = (_text(v) or "").lower()
    return True if t in ("yes", "y", "true", "1") else False if t in ("no", "n", "false", "0") else None
NEW = "__new__"


class ImportError_(ValueError):
    pass


def _dir(token: str) -> Path:
    if not token.isalnum():
        raise ImportError_("Bad import id")
    return settings.import_dir / token


def _text(v: Any) -> Optional[str]:
    if v is None:
        return None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if isinstance(v, (datetime, date)):
        v = v.strftime("%m/%d/%Y")
    out = " ".join(str(v).split())
    return out or None


def _date(v: Any) -> tuple[Optional[str], Optional[str]]:
    """Return (iso date, problem)."""
    if v is None or (isinstance(v, str) and not v.strip()):
        return None, None
    if isinstance(v, datetime):
        return v.date().isoformat(), None
    if isinstance(v, date):
        return v.isoformat(), None
    for fmt in ("%m/%d/%Y", "%m/%d/%y", "%Y-%m-%d"):
        try:
            return datetime.strptime(str(v).strip(), fmt).date().isoformat(), None
        except ValueError:
            pass
    return None, f"Date Purchased “{v}” is not a valid date – left blank"


def _money(v: Any) -> tuple[Optional[str], Optional[str]]:
    if v is None or v == "":
        return None, None
    if isinstance(v, (int, float, Decimal)):
        return str(Decimal(str(v)).quantize(Decimal("0.01"))), None
    try:
        m = to_money(str(v))
        return (str(m) if m is not None else None), None
    except (ValueError, InvalidOperation):
        return None, f"“{v}” is not a valid amount – left blank"


# ---------------------------------------------------------------------------
def stage(workbook_name: str, workbook_bytes: bytes) -> str:
    """Save the uploaded workbook and parse it. Returns an import token."""
    token = secrets.token_hex(8)
    d = _dir(token)
    d.mkdir(parents=True)
    wb_path = d / ("workbook" + (Path(workbook_name).suffix.lower() or ".xlsx"))
    wb_path.write_bytes(workbook_bytes)
    try:
        plan = parse(wb_path)
    except Exception as exc:  # noqa: BLE001
        shutil.rmtree(d, ignore_errors=True)
        raise ImportError_(f"Could not read the workbook: {exc}") from exc
    (d / "plan.json").write_text(json.dumps(plan, indent=1))
    return token


def parse(path: Path) -> dict:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # openpyxl warns about Excel features it doesn't use
        wb = load_workbook(path, data_only=True, read_only=False, keep_vba=False)
    index_name = next((n for n in wb.sheetnames
                       if n.strip().lower() in ("index_lists", "index_list")), None)
    if "Firearms_List" not in wb.sheetnames or not index_name:
        raise ImportError_("The workbook needs the Firearms_List and Index_List(s) worksheets.")

    # ---- Index_Lists ----
    il = wb[index_name]
    headers = {(_text(c.value) or ""): c.column for c in il[1] if c.value}
    lists: dict[str, list[str]] = {slug: [] for slug in LIST_HEADERS.values()}
    sellers: list[dict] = []
    thread_sizes: list[dict] = []
    for row in il.iter_rows(min_row=2):
        cells = {c.column: c.value for c in row}
        for h, slug in LIST_HEADERS.items():
            col = headers.get(h)
            v = _text(cells.get(col)) if col else None
            if v and v.lower() not in (x.lower() for x in lists[slug]):
                lists[slug].append(v)
        tc = headers.get("Thread Size") or headers.get("Threaded Barrel Size and Thread")
        tv = _text(cells.get(tc)) if tc else None
        if tv and tv.lower() not in (x["name"].lower() for x in thread_sizes):
            dc = headers.get(THREAD_DESC_HEADER)
            thread_sizes.append({"name": tv, "description": _text(cells.get(dc)) if dc else None})
        sc, cc = headers.get("Purchased From"), headers.get("City/State")
        sv = _text(cells.get(sc)) if sc else None
        if sv and sv.lower() not in (x["name"].lower() for x in sellers):
            sellers.append({"name": sv, "city_state": _text(cells.get(cc)) if cc else None})

    # ---- Firearms_List ----
    fl = wb["Firearms_List"]
    fh = {}
    for c in fl[1]:
        if c.value:
            h = _text(c.value) or ""
            fh[HEADER_ALIASES.get(h, h)] = c.column
    required = ["Manufacturer", "Model"]
    for r in required:
        if r not in fh:
            raise ImportError_(f"Firearms_List is missing the “{r}” column.")

    def get(cells, name):
        col = fh.get(name)
        return cells.get(col) if col else None

    rows = []
    for row in fl.iter_rows(min_row=2):
        cells = {c.column: c.value for c in row}
        mfr = _text(get(cells, "Manufacturer"))
        if not mfr:
            continue
        excel_row = row[0].row
        issues = []
        rn = _text(get(cells, "Record Number"))
        if not rn or rn.startswith("="):
            rn = str(excel_row - 1)
        rn = rn.zfill(3) if rn.isdigit() else rn
        dp, problem = _date(get(cells, "Date Purchased"))
        if problem:
            issues.append(problem)
        price, problem = _money(get(cells, "Price Paid"))
        if problem:
            issues.append("Price Paid " + problem)
        ocost, problem = _money(get(cells, "Sight/Scope Cost"))
        if problem:
            issues.append("Sight/Scope Cost " + problem)
        lcost, problem = _money(get(cells, "Light/Laser Cost"))
        if problem:
            issues.append("Light/Laser Cost " + problem)
        lookups = {h: _text(get(cells, h)) for h in ROW_LOOKUPS}
        serials = {}
        for key, col in (("serial_number", "Serial Number"), ("optic_serial", "Sight/Scope Serial Number"),
                         ("light_serial", "Light/Laser Serial Number")):
            v = _text(get(cells, col))
            if v and v.startswith("[unreadable"):
                issues.append(f"{col} contains “{v[:40]}…” (text from a FIT export that couldn't read "
                              "its serials) – left blank; enter the real serial after importing")
                v = None
            serials[key] = v
        rows.append({
            "excel_row": excel_row,
            "record_number": rn,
            "lookups": lookups,
            "model": _text(get(cells, "Model")) or "",
            "serial_number": serials["serial_number"],
            "barrel_length": _text(get(cells, "Barrel Length")),
            "capacity": _text(get(cells, "Capacity")),
            "city_state": _text(get(cells, "City/State")),
            "date_purchased": dp,
            "price_paid": price,
            "optic_model": _text(get(cells, "Sight/Scope Model Number")),
            "optic_serial": serials["optic_serial"],
            "optic_cost": ocost,
            "light_model": _text(get(cells, "Light/Laser Model")),
            "light_serial": serials["light_serial"],
            "light_cost": lcost,
            "yesno": {attr: _yesno(get(cells, col)) for col, attr in YES_NO_COLUMNS.items()},
            "accessories_text": _text(get(cells, "Accessories")),
            "notes": _text(get(cells, "Notes")),
            "unique_marks": _text(get(cells, "Unique Marks")),
            "issues": issues,
        })
    rns = [r["record_number"] for r in rows]
    for r in rows:
        if rns.count(r["record_number"]) > 1:
            r["issues"].append(f"Record number {r['record_number']} appears more than once")
    return {"lists": lists, "sellers": sellers, "thread_sizes": thread_sizes, "rows": rows}


def load_plan(token: str) -> dict:
    p = _dir(token) / "plan.json"
    if not p.exists():
        raise ImportError_("This import has expired – upload the workbook again.")
    return json.loads(p.read_text())


def _renumber(db: Session, rows: list) -> Optional[str]:
    """Adding to a database that already has firearms (4.4): the spreadsheet's record numbers are dropped
    and the rows get the next free numbers, in spreadsheet order. Returns the first number, or None when
    the database is empty (then the spreadsheet's own numbers are kept)."""
    if not db.query(Firearm).count():
        for r in rows:
            r["record_number"] = r.get("sheet_record") or r["record_number"]
        return None
    from .inventory import next_record_number
    start = int(next_record_number(db))
    for i, r in enumerate(rows):
        r.setdefault("sheet_record", r["record_number"])
        r["record_number"] = str(start + i).zfill(3)
    return str(start).zfill(3)


def preview(db: Session, token: str) -> dict:
    """Work out everything the user needs to decide before committing."""
    plan = load_plan(token)
    first = _renumber(db, plan["rows"])
    if first:      # the spreadsheet's numbers aren't used, so repeats in it don't matter
        for r in plan["rows"]:
            r["issues"] = [m for m in r["issues"] if not m.startswith("Record number ")]
    known: dict[str, list[str]] = {}
    for slug, names in plan["lists"].items():
        db_names = [x.name for x in ordered(db, KINDS[slug].model)]
        known[slug] = sorted({*names, *db_names}, key=str.lower)
    known["sellers"] = sorted({*(s["name"] for s in plan["sellers"]),
                               *(x.name for x in ordered(db, Seller))}, key=str.lower)

    unmatched: list[dict] = []
    seen = set()
    for r in plan["rows"]:
        for header, (slug, _) in ROW_LOOKUPS.items():
            v = r["lookups"].get(header)
            if not v or (slug, v.lower()) in seen:
                continue
            if v.lower() in (k.lower() for k in known[slug]):
                continue
            seen.add((slug, v.lower()))
            close = difflib.get_close_matches(v, known[slug], n=1, cutoff=0.85)
            unmatched.append({"slug": slug, "label": KINDS[slug].label, "value": v,
                              "suggest": close[0] if close else None,
                              "rows": [x["record_number"] for x in plan["rows"]
                                       if (x["lookups"].get(header) or "").lower() == v.lower()]})

    seller_cs = {s["name"].lower(): s["city_state"] for s in plan["sellers"]}
    for x in ordered(db, Seller):
        seller_cs.setdefault(x.name.lower(), x.city_state)
    conflicts = []
    for r in plan["rows"]:
        seller = r["lookups"].get("Purchased From")
        if not seller:
            continue
        listed = seller_cs.get(seller.lower())
        if listed and r["city_state"] and listed.lower() != r["city_state"].lower():
            conflicts.append({"record_number": r["record_number"], "row": r["excel_row"], "seller": seller,
                              "row_value": r["city_state"], "seller_value": listed,
                              "title": f"{r['lookups'].get('Manufacturer')} {r['model']}"})

    issues = [{"record_number": r["record_number"], "msg": m}
              for r in plan["rows"] for m in r["issues"]]
    # duplicate serial numbers within the spreadsheet
    from .serials import _same_maker, normalize
    seen: dict[str, list] = {}
    for r in plan["rows"]:
        lk = r["lookups"]
        for kind, val, mfr in (("Serial Number", r.get("serial_number"), lk.get("Manufacturer")),
                               ("Sight/Scope Serial", r.get("optic_serial"), lk.get("Sight/Scope Manufacturer")),
                               ("Light/Laser Serial", r.get("light_serial"), lk.get("Light/Laser Manufacturer"))):
            n = normalize(val)
            if n:
                seen.setdefault(n, []).append((r["record_number"], kind, val, mfr or ""))
    serial_dups = []
    for n, items in seen.items():
        group = [it for it in items if any(o is not it and _same_maker(it[3], o[3]) for o in items)]
        if len(group) > 1:
            serial_dups.append({"serial": group[0][2],
                                "where": [f"record {rn} ({kind})" for rn, kind, _, _ in group]})
    existing = db.query(Firearm).count()
    if existing:   # serials that are already in FIT
        from .serials import SerialEntry, conflicts as serial_conflicts
        cands = []
        for r in plan["rows"]:
            lk = r["lookups"]
            for field, kind, mfr in (("serial_number", "Serial Number", lk.get("Manufacturer")),
                                     ("optic_serial", "Sight/Scope Serial", lk.get("Sight/Scope Manufacturer")),
                                     ("light_serial", "Light/Laser Serial", lk.get("Light/Laser Manufacturer"))):
                if r.get(field):
                    cands.append(SerialEntry(("import", r["excel_row"], field), kind, r[field], mfr or "",
                                             f"record {r['record_number']} ({kind})", ""))
        for c, e in serial_conflicts(db, cands):
            if e.key[0] != "import":
                serial_dups.append({"serial": c.serial, "where": [c.owner, f"already in FIT: {e.owner}"]})
    plan["_preview"] = {"unmatched": unmatched, "conflicts": conflicts}
    (_dir(token) / "plan.json").write_text(json.dumps(plan, indent=1))
    return {
        "token": token, "rows": plan["rows"], "lists": plan["lists"], "sellers": plan["sellers"],
        "known": known, "unmatched": unmatched, "conflicts": conflicts,
        "issues": issues, "existing": existing, "serial_dups": serial_dups, "first_record": first,
        "last_record": plan["rows"][-1]["record_number"] if first and plan["rows"] else None,
    }


def commit(db: Session, token: str, form) -> dict:
    plan = load_plan(token)
    pv = plan.get("_preview") or {}
    # Numbers are worked out again now, in case a firearm was added since the preview.
    first = _renumber(db, plan["rows"])
    existing_before = db.query(Firearm).count()
    d = _dir(token)

    # 1. Lists from Index_Lists
    for slug, names in plan["lists"].items():
        for n in names:
            get_or_create(db, KINDS[slug].model, n)
    for s in plan["sellers"]:
        obj = get_or_create(db, Seller, s["name"])
        if s.get("city_state"):
            obj.city_state = s["city_state"]
    for t in plan.get("thread_sizes", []):
        obj = get_or_create(db, ThreadSize, t["name"])
        if t.get("description"):
            obj.description = t["description"]
    db.flush()

    # 2. Decisions for values not found in the lists
    mapping: dict[tuple[str, str], str] = {}
    for i, u in enumerate(pv.get("unmatched", [])):
        choice = form.get(f"map_{i}") or NEW
        mapping[(u["slug"], u["value"].lower())] = u["value"] if choice == NEW else choice
    keep_row = {c["row"]: (form.get(f"cs_{c['row']}") or "row") == "row"
                for c in pv.get("conflicts", [])}

    def resolve(slug: str, value: Optional[str]):
        if not value:
            return None
        name = mapping.get((slug, value.lower()), value)
        return get_or_create(db, KINDS[slug].model, name)

    # 3. Firearms
    created, problems = 0, []
    for r in plan["rows"]:
        f = Firearm(record_number=r["record_number"], model=r["model"],
                    is_sold=False, cr_eligible=False)
        for header, (slug, attr) in ROW_LOOKUPS.items():
            obj = resolve(slug, r["lookups"].get(header))
            if attr and obj:
                setattr(f, attr, obj.id)
        omfr_name = r["lookups"].get("Sight/Scope Manufacturer")
        if r["optic_model"]:
            if omfr_name:
                omfr = resolve("optic-manufacturers", omfr_name)
                f.optic_model_id = get_or_create(db, OpticModel, r["optic_model"],
                                                 optic_manufacturer_id=omfr.id).id
            else:
                problems.append(f"{r['record_number']}: sight model “{r['optic_model']}” has no "
                                "manufacturer – added to Notes")
                r["notes"] = ((r["notes"] or "") + f" Sight/Scope model: {r['optic_model']}").strip()
        lmfr_name = r["lookups"].get("Light/Laser Manufacturer")
        if r.get("light_model"):
            if lmfr_name:
                lmfr = resolve("light-manufacturers", lmfr_name)
                f.light_model_id = get_or_create(db, LightModel, r["light_model"],
                                                 light_manufacturer_id=lmfr.id).id
            else:
                problems.append(f"{r['record_number']}: light/laser model “{r['light_model']}” has "
                                "no manufacturer – added to Notes")
                r["notes"] = ((r["notes"] or "") + f" Light/Laser model: {r['light_model']}").strip()
        f.light_serial = r.get("light_serial")
        f.light_cost = Decimal(r["light_cost"]) if r.get("light_cost") else None
        for attr, v in (r.get("yesno") or {}).items():
            setattr(f, attr, v)
        if f.threaded_barrel is not True and f.thread_size_id:
            if r.get("yesno", {}).get("threaded_barrel") is None:
                f.threaded_barrel = True  # a thread size implies a threaded barrel
            else:
                f.thread_size_id = None
        seller = f.seller_id and db.get(Seller, f.seller_id)
        cs = r["city_state"]
        if seller and (not cs or not keep_row.get(r["excel_row"], True)):
            cs = seller.city_state or cs
        f.city_state = cs
        for k in ("serial_number", "barrel_length", "capacity", "optic_serial",
                  "accessories_text", "notes", "unique_marks"):
            setattr(f, k, r[k])
        f.date_purchased = date.fromisoformat(r["date_purchased"]) if r["date_purchased"] else None
        f.price_paid = Decimal(r["price_paid"]) if r["price_paid"] else None
        f.optic_cost = Decimal(r["optic_cost"]) if r["optic_cost"] else None
        db.add(f)
        db.flush()
        created += 1

    from ..audit import log_event
    if first:
        last = plan["rows"][-1]["record_number"]
        log_event(db, "import", f"Spreadsheet import: {created} firearms added to the {existing_before} "
                                f"already in FIT, as records {first}–{last}")
    else:
        log_event(db, "import", f"Spreadsheet import: {created} firearms")
    db.commit()
    from . import keycheck
    keycheck.check(db)
    shutil.rmtree(d, ignore_errors=True)
    return {"created": created, "problems": problems, "first_record": first,
            "last_record": plan["rows"][-1]["record_number"] if first and plan["rows"] else None}


def discard(token: str) -> None:
    shutil.rmtree(_dir(token), ignore_errors=True)

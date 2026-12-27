"""CSV / Excel export of everything (sold firearms included)."""
import csv
import io

from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
from sqlalchemy.orm import Session

from ..models import Accessory, Ammo
from . import inventory

from ..crypto import is_unreadable


def _ser(v) -> str:
    return "" if not v or is_unreadable(v) else v


FIREARM_COLUMNS = [
    ("Record Number", lambda f: f.record_number),
    ("Style", lambda f: f.style.name if f.style else ""),
    ("Manufacturer", lambda f: f.manufacturer_name),
    ("Model", lambda f: f.model),
    ("Serial Number", lambda f: _ser(f.serial_number)),
    ("Finish", lambda f: f.finish.name if f.finish else ""),
    ("Caliber/Gauge", lambda f: f.caliber.name if f.caliber else ""),
    ("Action", lambda f: f.action.name if f.action else ""),
    ("Grip/Stock Material", lambda f: f.grip_material.name if f.grip_material else ""),
    ("Barrel Length", lambda f: f.barrel_length or ""),
    ("Capacity", lambda f: f.capacity or ""),
    ("Location", lambda f: f.location.name if f.location else ""),
    ("Purchased From", lambda f: f.seller.name if f.seller else ""),
    ("City/State", lambda f: f.city_state or ""),
    ("Date Purchased", lambda f: f.date_purchased),
    ("Price Paid", lambda f: f.price_paid),
    ("Sights", lambda f: f.sight_type.name if f.sight_type else ""),
    ("Sight/Scope Manufacturer", lambda f: f.optic_manufacturer_name),
    ("Sight/Scope Model Number", lambda f: f.optic_model_name),
    ("Sight/Scope Serial Number", lambda f: _ser(f.optic_serial)),
    ("Sight/Scope Cost", lambda f: f.optic_cost),
    ("Sight/Scope Name", lambda f: f.optic_name or ""),
    ("Sight/Scope Category", lambda f: f.optic_category.name if f.optic_category else ""),
    ("Sight/Scope Location", lambda f: (f.optic_location or f.location).name if (f.optic_location or f.location) else ""),
    ("Sight/Scope Notes", lambda f: f.optic_notes or ""),
    ("Ported", lambda f: {True: "Yes", False: "No"}.get(f.ported, "")),
    ("Compensated", lambda f: {True: "Yes", False: "No"}.get(f.compensated, "")),
    ("Threaded Barrel", lambda f: {True: "Yes", False: "No"}.get(f.threaded_barrel, "")),
    ("Threaded Barrel Size and Thread", lambda f: f.thread_size_name),
    ("Light/Laser Manufacturer", lambda f: f.light_manufacturer_name),
    ("Light/Laser Model", lambda f: f.light_model_name),
    ("Light/Laser Serial Number", lambda f: _ser(f.light_serial)),
    ("Light/Laser Cost", lambda f: f.light_cost),
    ("Light/Laser Name", lambda f: f.light_name or ""),
    ("Light/Laser Category", lambda f: f.light_category.name if f.light_category else ""),
    ("Light/Laser Location", lambda f: (f.light_location or f.location).name if (f.light_location or f.location) else ""),
    ("Light/Laser Notes", lambda f: f.light_notes or ""),
    ("Linked Accessories Cost", lambda f: f.accessories_cost),
    ("Work Performed", lambda f: f.work_text),
    ("Work Performed Cost", lambda f: f.work_cost),
    ("Total Cost", lambda f: f.total_cost),
    ("Accessories", lambda f: f.accessories_text or ""),
    ("Notes", lambda f: f.notes or ""),
    ("Unique Marks", lambda f: f.unique_marks or ""),
    ("Year of Manufacture", lambda f: f.year_of_manufacture),
    ("Condition", lambda f: f.condition_grade or ""),
    ("C&R Eligible", lambda f: "Yes" if f.cr_eligible else ""),
    ("Prior Owners", lambda f: f.prior_owners or ""),
    ("Sold", lambda f: "Yes" if f.is_sold else "No"),
    ("Sold To", lambda f: f.sold_to or ""),
    ("Sold Date", lambda f: f.sold_date),
    ("Sold Price", lambda f: f.sold_price),
    ("Photo Count", lambda f: len(f.photos)),
]


def _firearms(db: Session):
    return sorted(inventory.all_firearms(db, status="all"), key=inventory.sort_key_record)


def firearms_csv(db: Session) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([c for c, _ in FIREARM_COLUMNS])
    for f in _firearms(db):
        w.writerow(["" if (v := fn(f)) is None else v for _, fn in FIREARM_COLUMNS])
    return ("﻿" + buf.getvalue()).encode("utf-8")  # BOM so Excel reads UTF-8


def _sheet(ws, header, rows, money_cols=(), date_cols=()):
    ws.append(header)
    for c in ws[1]:
        c.font = Font(bold=True)
    for r in rows:
        ws.append(["" if v is None else v for v in r])
    for idx in money_cols:
        for cell in ws.iter_cols(min_col=idx, max_col=idx, min_row=2):
            for c in cell:
                c.number_format = '"$"#,##0.00'
    for idx in date_cols:
        for cell in ws.iter_cols(min_col=idx, max_col=idx, min_row=2):
            for c in cell:
                c.number_format = "mm/dd/yyyy"
    for i, h in enumerate(header, start=1):
        width = max([len(str(h))] + [len(str(c.value or "")) for c in ws[get_column_letter(i)]])
        ws.column_dimensions[get_column_letter(i)].width = min(max(10, width + 2), 50)
    ws.freeze_panes = "A2"


def workbook(db: Session) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Firearms"
    header = [c for c, _ in FIREARM_COLUMNS]
    money = [header.index(h) + 1 for h in ("Price Paid", "Sight/Scope Cost", "Light/Laser Cost",
                                           "Linked Accessories Cost", "Work Performed Cost",
                                           "Total Cost", "Sold Price")]
    dates = [header.index(h) + 1 for h in ("Date Purchased", "Sold Date")]
    _sheet(ws, header, ([fn(f) for _, fn in FIREARM_COLUMNS] for f in _firearms(db)),
           money, dates)

    ammo = sorted(db.query(Ammo).all(), key=lambda a: (a.caliber.name if a.caliber else "").lower())
    _sheet(wb.create_sheet("Ammo"), ["Caliber", "Brand", "Load", "Quantity", "Location", "Notes"],
           ([a.caliber.name if a.caliber else "", a.brand, a.load, a.quantity,
             a.location.name if a.location else "", a.notes] for a in ammo))

    from . import inventory
    acc = sorted(inventory.all_accessories(db), key=lambda a: a.name.lower())
    rows = [["Separate", a.name, a.category_name, a.manufacturer, a.model, _ser(a.serial_number),
             a.qty, a.cost, a.line_cost, a.effective_location.name if a.effective_location else "",
             f"{a.firearm.record_number} {a.firearm.title}" if a.firearm else "", a.notes]
            for a in acc]
    rows += [["On firearm", m["name"], m["category"], m["manufacturer"], m["model"], _ser(m["serial"]),
              1, m["cost"], m["cost"], m["location"].name if m["location"] else "",
              f"{m['firearm'].record_number} {m['firearm'].title}",
              " · ".join(x for x in (m["detail"], m["notes"]) if x)]
             for m in inventory.mounted_accessories(db)]
    _sheet(wb.create_sheet("Accessories"),
           ["Source", "Name", "Category", "Manufacturer", "Model", "Serial Number", "Quantity",
            "Cost Each", "Total Cost", "Location", "Firearm", "Notes"], rows, money_cols=(8, 9))
    work = [[f.record_number, f.title, w.date_done, w.company or "", w.work or "", w.cost]
            for f in _firearms(db) for w in f.work_records]
    _sheet(wb.create_sheet("Work Performed"),
           ["Record Number", "Firearm", "Date", "Company", "Work Performed", "Cost"], work,
           money_cols=(6,), date_cols=(3,))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()

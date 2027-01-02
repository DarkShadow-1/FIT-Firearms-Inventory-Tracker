import io
import zipfile
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from sqlalchemy.orm import Session

from ..audit import log_event
from ..db import get_db
from ..models import Ammo, Firearm
from ..services import export, inventory, pdf
from ..web import render

router = APIRouter()

REPORTS = [
    # (number, title, description, kind, no_price)
    (1, "All Individual PDF Datasheets",
     "Every firearm on its own Datasheet. Print one per page, or save one PDF file per firearm "
     "into a folder you choose.", "individual", False),
    (2, "All Individual PDF Datasheets w/No Price",
     "Same as report 1 using the Datasheet_NP layout (no prices).", "individual", True),
    (3, "Complete Inventory PDF Datasheet",
     "One PDF file containing every firearm's Datasheet, one per page.", "complete", False),
    (4, "Complete Inventory PDF Datasheet w/No Price",
     "One PDF file containing every firearm's Datasheet_NP, one per page.", "complete", True),
    (5, "Single Individual Datasheet",
     "Pick a firearm by Manufacturer & Model.", "single", False),
    (6, "Single Individual Datasheet w/No Price",
     "Pick a firearm by Manufacturer & Model (no prices).", "single", True),
    (7, "Firearms Inventory Summary",
     "Sum_List: Rec Num, Firearm, Caliber, Sight, and Price, with a grand total.", "summary", False),
    (8, "Accessories List",
     "All accessories – separate ones and each firearm's sight/scope and light/laser – grouped by "
     "category with subtotals, or just one category.", "accessories", False),
    (9, "All Individual Accessory Datasheets",
     "Every accessory on its own Datasheet with its 3 photos and prices, one per page.", "acc_all", False),
    (10, "Single Accessory Datasheet",
     "Pick an accessory.", "acc_single", False),
    (11, "All Individual Accessory Datasheets w/No Price",
     "Same as report 9 without prices.", "acc_all", True),
    (12, "Single Accessory Datasheet w/No Price",
     "Pick an accessory (no prices).", "acc_single", True),
    (13, "Ammo List",
     "All ammo in FIT, grouped by caliber / gauge with subtotals and a total.", "ammo_all", False),
    (14, "Ammo List – Specific Caliber / Gauge",
     "All ammo of one caliber / gauge – pick it below. Same layout as report 13.", "ammo_cal", False),
    (15, "Ammo Summary",
     "Total rounds of each caliber / gauge, with a grand total.", "ammo_sum", False),
    (16, "Total Valuation Report",
     "What was paid, by category – firearms, sights / scopes, lights / lasers, linked and unlinked "
     "accessories, work performed – and the total. Like the dashboard's cost panel.", "valuation", False),
]


def _ammo(db, caliber: str = ""):
    """(entries, caliber name) – every entry, or one caliber ("none" = entries without a caliber)."""
    items = db.query(Ammo).all()
    if not caliber:
        return items, ""
    if caliber == "none":
        return [a for a in items if a.caliber_id is None], pdf.NO_CALIBER
    try:
        cid = int(caliber)
    except ValueError:
        raise HTTPException(404)
    items = [a for a in items if a.caliber_id == cid]
    if not items:
        raise HTTPException(404)
    return items, items[0].caliber.name


def _ammo_choices(db):
    return [{"id": "none" if g["name"] == pdf.NO_CALIBER else g["rows"][0].caliber_id, "name": g["name"],
             "rounds": g["total"], "filename": pdf.ammo_filename(g["name"])}
            for g in pdf.ammo_groups(db.query(Ammo).all())]


def _accessories_for_reports(db):
    """Separate accessories, A–Z – leaving out those on sold firearms (like the firearm reports)."""
    from ..routes.accessory_photos import accessory_order
    return [a for a in accessory_order(db) if not (a.firearm and a.firearm.is_sold)]


def _pdf(data: bytes, filename: str, download: bool) -> Response:
    disp = "attachment" if download else "inline"
    return Response(data, media_type="application/pdf", headers={
        "Content-Disposition": f"{disp}; filename*=UTF-8''{quote(filename)}",
        "Cache-Control": "no-store"})


@router.get("/reports")
def reports_page(request: Request, db: Session = Depends(get_db)):
    active = inventory.for_reports(db)
    choices = sorted(active, key=inventory.sort_key_inventory)
    return render(request, "reports/index.html", {"reports": REPORTS, "choices": choices,
                                                   "count": len(active),
                                                   "fname": pdf.datasheet_filename,
                                                   "acc_categories": inventory.accessory_report_categories(db),
                                                   "acc_choices": _accessories_for_reports(db),
                                                   "acc_ds_name": pdf.accessory_filename,
                                                   "acc_fname": pdf.accessories_filename,
                                                   "ammo_choices": _ammo_choices(db),
                                                   "ammo_count": db.query(Ammo).count()})


@router.get("/reports/datasheet/{fid}.pdf")
def single_datasheet(fid: int, np: int = 0, dl: int = 0, db: Session = Depends(get_db)):
    f = db.get(Firearm, fid)
    if not f:
        raise HTTPException(404)
    return _pdf(pdf.datasheets([f], bool(np)), pdf.datasheet_filename(f, bool(np)), bool(dl))


@router.get("/reports/complete.pdf")
def complete(np: int = 0, dl: int = 0, db: Session = Depends(get_db)):
    items = inventory.for_reports(db)
    name = "Firearms Inventory - All" + (" - NP" if np else "") + ".pdf"
    data = pdf.datasheets(items, bool(np))
    log_event(db, "export", f"{name} ({len(items)} firearms)")
    db.commit()
    return _pdf(data, name, bool(dl))


@router.get("/reports/individual.json")
def individual_list(np: int = 0, db: Session = Depends(get_db)):
    items = inventory.for_reports(db)
    names = pdf.unique_filenames(items, bool(np))
    log_event(db, "export", f"Individual datasheets{' (no price)' if np else ''} "
                            f"({len(items)} files)")
    db.commit()
    return JSONResponse([{"url": f"/reports/datasheet/{f.id}.pdf?np={np}&dl=1", "filename": n}
                         for f, n in zip(items, names)])


@router.get("/reports/individual.zip")
def individual_zip(np: int = 0, db: Session = Depends(get_db)):
    items = inventory.for_reports(db)
    names = pdf.unique_filenames(items, bool(np))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f, n in zip(items, names):
            z.writestr(n, pdf.datasheets([f], bool(np)))
    zipname = "Firearms Datasheets" + (" - NP" if np else "") + ".zip"
    log_event(db, "export", f"{zipname} ({len(items)} files)")
    db.commit()
    return Response(buf.getvalue(), media_type="application/zip", headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(zipname)}"})


@router.get("/reports/summary.pdf")
def summary(dl: int = 0, db: Session = Depends(get_db)):
    items = inventory.for_reports(db)
    return _pdf(pdf.summary_list(items), "Firearms Inventory Summary.pdf", bool(dl))


# ---- print pages: same layouts as HTML, printed with the browser's dialog -----
def _html(body: str) -> HTMLResponse:
    return HTMLResponse(body, headers={"Cache-Control": "no-store"})


@router.get("/reports/print/datasheet/{fid}")
def print_single(fid: int, np: int = 0, db: Session = Depends(get_db)):
    f = db.get(Firearm, fid)
    if not f:
        raise HTTPException(404)
    return _html(pdf.datasheets_html([f], bool(np)))


@router.get("/reports/print/complete")
def print_complete(np: int = 0, db: Session = Depends(get_db)):
    items = inventory.for_reports(db)
    log_event(db, "print", f"Printed all datasheets{' (no price)' if np else ''} "
                           f"({len(items)} firearms)")
    db.commit()
    return _html(pdf.datasheets_html(items, bool(np)))


@router.get("/reports/print/summary")
def print_summary(db: Session = Depends(get_db)):
    return _html(pdf.summary_html(inventory.for_reports(db)))


def _acc_category(category: str):
    return None if not category or category == "__all__" else category


def _acc_rows(db, category, show, firearm, location, q):
    """Report rows + label. The Accessories page passes its filters (Search, Show, Category, Firearm,
    Location), so what's printed or saved is what's on screen; the Reports page passes a category."""
    cat = _acc_category(category)
    label = inventory.accessories_filter_label(db, show, "", firearm, location, q)
    if label and cat:
        label = f"{cat} · {label}"
    rows = inventory.accessories_report(db, cat, show=show or "all", firearm=firearm, location=location, q=q)
    return rows, cat, label


@router.get("/reports/accessories.pdf")
def accessories_pdf(category: str = "", show: str = "all", firearm: str = "", location: str = "", q: str = "",
                    dl: int = 0, db: Session = Depends(get_db)):
    rows, cat, label = _acc_rows(db, category, show, firearm, location, q)
    return _pdf(pdf.accessories_list(rows, cat, label), pdf.accessories_filename(cat, label), bool(dl))


@router.get("/reports/print/accessories")
def accessories_print(category: str = "", show: str = "all", firearm: str = "", location: str = "", q: str = "",
                      db: Session = Depends(get_db)):
    rows, cat, label = _acc_rows(db, category, show, firearm, location, q)
    return _html(pdf.accessories_html(rows, cat, label))


# ---- accessory datasheets (reports 9-12, and the accessory page) ----------------------
def _accessory(db, aid):
    from ..models import Accessory
    a = db.get(Accessory, aid)
    if not a:
        raise HTTPException(404)
    return a


@router.get("/reports/accessory/{aid}.pdf")
def accessory_datasheet(aid: int, np: int = 0, dl: int = 0, db: Session = Depends(get_db)):
    a = _accessory(db, aid)
    return _pdf(pdf.accessory_datasheets([a], bool(np)), pdf.accessory_filename(a, bool(np)), bool(dl))


@router.get("/reports/print/accessory/{aid}")
def accessory_print(aid: int, np: int = 0, db: Session = Depends(get_db)):
    return _html(pdf.accessory_datasheets_html([_accessory(db, aid)], bool(np)))


@router.get("/reports/accessories-all.pdf")
def accessories_all(np: int = 0, dl: int = 0, db: Session = Depends(get_db)):
    items = _accessories_for_reports(db)
    name = "Accessory Datasheets - All" + (" - NP" if np else "") + ".pdf"
    data = pdf.accessory_datasheets(items, bool(np))
    log_event(db, "export", f"{name} ({len(items)} accessories)")
    db.commit()
    return _pdf(data, name, bool(dl))


@router.get("/reports/print/accessories-all")
def accessories_all_print(np: int = 0, db: Session = Depends(get_db)):
    items = _accessories_for_reports(db)
    log_event(db, "print", f"Printed all accessory datasheets{' (no price)' if np else ''} ({len(items)} accessories)")
    db.commit()
    return _html(pdf.accessory_datasheets_html(items, bool(np)))


# ---- data exports (include sold firearms) -----------------------------------
@router.get("/export/firearms.csv")
def export_csv(db: Session = Depends(get_db)):
    data = export.firearms_csv(db)
    log_event(db, "export", "Firearms CSV export")
    db.commit()
    return Response(data, media_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": "attachment; filename=FIT-firearms.csv"})


@router.get("/export/fit-export.xlsx")
def export_xlsx(db: Session = Depends(get_db)):
    data = export.workbook(db)
    log_event(db, "export", "Excel export")
    db.commit()
    return Response(data, media_type=(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        headers={"Content-Disposition": "attachment; filename=FIT-export.xlsx"})


# ---- ammo reports (4.5) ---------------------------------------------------------------
@router.get("/reports/ammo.pdf")
def ammo_pdf(caliber: str = "", dl: int = 0, db: Session = Depends(get_db)):
    items, name = _ammo(db, caliber)
    return _pdf(pdf.ammo_list(items, name), pdf.ammo_filename(name), bool(dl))


@router.get("/reports/print/ammo")
def ammo_print(caliber: str = "", db: Session = Depends(get_db)):
    items, name = _ammo(db, caliber)
    return _html(pdf.ammo_list_html(items, name))


@router.get("/reports/ammo-summary.pdf")
def ammo_summary_pdf(dl: int = 0, db: Session = Depends(get_db)):
    return _pdf(pdf.ammo_summary(db.query(Ammo).all()), "Ammo Summary.pdf", bool(dl))


@router.get("/reports/print/ammo-summary")
def ammo_summary_print(db: Session = Depends(get_db)):
    return _html(pdf.ammo_summary_html(db.query(Ammo).all()))


# ---- report 16: Total Valuation (4.7) ----------------------------------------------------
@router.get("/reports/valuation.pdf")
def valuation_pdf(dl: int = 0, db: Session = Depends(get_db)):
    return _pdf(pdf.valuation(db), "Total Valuation Report.pdf", bool(dl))


@router.get("/reports/print/valuation")
def valuation_print(db: Session = Depends(get_db)):
    return _html(pdf.valuation_html(db))

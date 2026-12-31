from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..audit import log_event
from ..crypto import is_unreadable
from ..db import get_db
from ..lookups import KINDS, ordered
from ..models import Accessory, Firearm, LightManufacturer, LightModel, OpticManufacturer, OpticModel
from ..services import inventory, media, pdf
from ..web import confirm_duplicates, flash, redirect, render, s, to_date, to_int, to_money

router = APIRouter(prefix="/firearms")

# (form field, lookup slug, label) in workbook order
FK_FIELDS = [
    ("style_id", "styles", "Style"),
    ("manufacturer_id", "manufacturers", "Manufacturer"),
    ("finish_id", "finishes", "Finish"),
    ("caliber_id", "calibers", "Caliber / Gauge"),
    ("action_id", "actions", "Action"),
    ("grip_material_id", "grip-materials", "Grip / Stock Material"),
    ("location_id", "locations", "Storage Location"),
    ("seller_id", "sellers", "Purchased From"),
    ("sight_type_id", "sight-types", "Sights"),
    ("thread_size_id", "thread-sizes", "Threaded Barrel Size and Thread"),
]
YES_NO_FIELDS = [("ported", "Ported"), ("compensated", "Compensated"),
                 ("threaded_barrel", "Threaded Barrel")]
TEXT_FIELDS = ["model", "serial_number", "barrel_length", "capacity", "city_state",
               "optic_serial", "light_serial", "accessories_text", "notes", "unique_marks",
               "condition_grade", "prior_owners"]


def _get(db: Session, fid: int) -> Firearm:
    f = db.get(Firearm, fid)
    if not f:
        raise HTTPException(404, "Firearm not found")
    return f


def _form_ctx(db: Session, f: Firearm, errors=None, values=None) -> dict:
    opts = {}
    for field, slug, _ in FK_FIELDS:
        opts[slug] = ordered(db, KINDS[slug].model, active_only=True,
                             include_id=getattr(f, field, None))
    return {
        "f": f, "fk_fields": FK_FIELDS, "opts": opts,
        "optic_mfrs": ordered(db, OpticManufacturer, active_only=True),
        "optic_models": ordered(db, OpticModel, active_only=True, include_id=f.optic_model_id),
        "light_mfrs": ordered(db, LightManufacturer, active_only=True),
        "light_models": ordered(db, LightModel, active_only=True, include_id=f.light_model_id),
        "yes_no_fields": YES_NO_FIELDS,
        "errors": errors or [], "v": values,
    }


def _apply_form(f: Firearm, form) -> list[str]:
    errors = []
    for field, _, _ in FK_FIELDS:
        setattr(f, field, to_int(form.get(field)))
    for field in TEXT_FIELDS:
        v = s(form.get(field))
        if field in ("serial_number", "optic_serial", "light_serial") and is_unreadable(v):
            continue  # keep what is stored; never save the "unreadable" message as a serial
        setattr(f, field, v)
    f.model = s(form.get("model")) or ""
    f.optic_model_id = to_int(form.get("optic_model_id"))
    f.light_model_id = to_int(form.get("light_model_id"))
    for field, _ in YES_NO_FIELDS:
        v = (form.get(field) or "").lower()
        setattr(f, field, True if v == "yes" else False if v == "no" else None)
    if f.threaded_barrel is not True:
        f.thread_size_id = None  # thread size only for a threaded barrel
    f.cr_eligible = form.get("cr_eligible") == "on"
    f.year_of_manufacture = to_int(form.get("year_of_manufacture"))
    for field, conv in (("date_purchased", to_date), ("price_paid", to_money),
                        ("optic_cost", to_money), ("light_cost", to_money)):
        try:
            setattr(f, field, conv(form.get(field)))
        except ValueError as e:
            errors.append(str(e))
    errors += _apply_work(f, form)
    rn = s(form.get("record_number"))
    if rn:
        f.record_number = rn.zfill(3) if rn.isdigit() else rn
    if not f.manufacturer_id:
        errors.append("Manufacturer is required.")
    if not f.model:
        errors.append("Model is required.")
    if not f.style_id:
        errors.append("Style is required.")
    return errors


def _slot_desc(f: Firearm, slot: str) -> str:
    """'Trijicon RMR (S/N 123)' – to notice a sight/light being changed on the firearm's form."""
    name = f.optic_manufacturer_name + " " + f.optic_model_name if slot == "optic" else \
        f.light_manufacturer_name + " " + f.light_model_name
    serial = getattr(f, f"{slot}_serial")
    return (name.strip() + (f" (S/N {serial})" if serial else "")).strip()


def _apply_work(f: Firearm, form) -> list[str]:
    """Work performed rows from the form: keep/update, add new ones, remove the ones taken out."""
    from ..models import WorkRecord
    if form.get("work_form") != "1":        # form without the section: leave the jobs alone
        return []
    errors = []
    ids, companies, works = form.getlist("work_id"), form.getlist("work_company"), form.getlist("work_desc")
    dates, costs = form.getlist("work_date"), form.getlist("work_cost")
    existing = {w.id: w for w in f.work_records}
    keep = set()
    for i in range(len(companies)):
        wid = to_int(ids[i] if i < len(ids) else None)
        company, work = s(companies[i]), s(works[i] if i < len(works) else "")
        date_raw, cost_raw = (dates[i] if i < len(dates) else ""), (costs[i] if i < len(costs) else "")
        if not any((company, work, s(date_raw), s(cost_raw))):
            continue                              # empty row
        try:
            when, cost = to_date(date_raw), to_money(cost_raw)
        except ValueError as e:
            errors.append(f"Work performed, row {i + 1}: {e}")
            continue
        w = existing.get(wid) if wid else None
        if w is None:
            w = WorkRecord()
            f.work_records.append(w)
        else:
            keep.add(wid)
        w.company, w.work, w.date_done, w.cost = company, work, when, cost
    if not errors:
        for wid, w in existing.items():
            if wid not in keep:
                f.work_records.remove(w)
    return errors


def _serial_check(db: Session, f: Firearm, form, request: Request, action: str):
    """If a serial on this firearm is already recorded elsewhere, return the "Save anyway" page."""
    if form.get("confirm_duplicates") == "1":
        return None
    from ..models import LightModel as _LM, Manufacturer as _M, OpticModel as _OM
    from ..services.serials import SerialEntry, conflicts
    with db.no_autoflush:
        mfr = db.get(_M, f.manufacturer_id).name if f.manufacturer_id else ""
        om = db.get(_OM, f.optic_model_id) if f.optic_model_id else None
        lm = db.get(_LM, f.light_model_id) if f.light_model_id else None
        label = f"{mfr} {f.model or ''}".strip()
        cands = [SerialEntry(("firearms", f.id, "serial_number"), "Firearm serial",
                             f.serial_number or "", mfr, label, ""),
                 SerialEntry(("firearms", f.id, "optic_serial"), "Sight/scope serial",
                             f.optic_serial or "", om.optic_manufacturer.name if om else "", label, ""),
                 SerialEntry(("firearms", f.id, "light_serial"), "Light/laser serial",
                             f.light_serial or "", lm.light_manufacturer.name if lm else "", label, "")]
        pairs = conflicts(db, cands)
    if not pairs:
        return None
    resp = confirm_duplicates(request, form, pairs, action)
    db.rollback()
    return resp


async def _save_uploads(db: Session, f: Firearm, form, request: Request) -> None:
    for up in form.getlist("photos"):
        if getattr(up, "filename", None):
            try:
                db.add(media.save_photo(f, up.filename, await up.read()))
            except media.PhotoError as e:
                flash(request, str(e), "warn")


async def _save_slot_uploads(db: Session, f: Firearm, form, request: Request) -> None:
    """Photos of its sight/scope and light/laser, from the firearm's own form (4.6)."""
    from .accessory_photos import Owner, save_uploads
    for slot, label in (("optic", "sight / scope"), ("light", "light / laser")):
        if not any(getattr(u, "filename", None) for u in form.getlist(f"{slot}_photos")):
            continue
        if not (getattr(f, f"{slot}_model_id") or getattr(f, f"{slot}_serial")
                or getattr(f, f"{slot}_cost") is not None or getattr(f, f"{slot}_name")):
            flash(request, f"The {label} photos weren't saved: fill in the {label} first (e.g. its model).", "warn")
            continue
        n = await save_uploads(Owner(db, firearm=f, slot=slot), form, request, field=f"{slot}_photos")
        if n:
            flash(request, f"Added {n} photo{'s' if n != 1 else ''} of the {label}.")


# ---------------------------------------------------------------------------
@router.get("")
def list_view(request: Request, q: str = "", status: str = "active", style: int = 0,
              caliber: int = 0, location: int = 0,
              sort: str = "inventory", db: Session = Depends(get_db)):
    items = inventory.all_firearms(db, status=status)
    if style == -1:                      # "(no style)" box on the dashboard
        items = [f for f in items if not f.style_id]
    elif style:
        items = [f for f in items if f.style_id == style]
    if caliber:
        items = [f for f in items if f.caliber_id == caliber]
    if location:
        items = [f for f in items if f.location_id == location]
    items = inventory.search(items, q)
    key = inventory.sort_key_record if sort == "record" else inventory.sort_key_inventory
    items.sort(key=key)
    styles = ordered(db, KINDS["styles"].model)
    total = sum((f.total_cost or 0) for f in items)
    from ..paging import paginate
    pager = paginate(request, items)
    return render(request, "firearms/list.html", {
        "items": pager["items"], "count": len(items), "pager": pager, "q": q, "status": status, "style": style, "sort": sort,
        "caliber": caliber, "location": location,
        "calibers": ordered(db, KINDS["calibers"].model), "locations": ordered(db, KINDS["locations"].model),
        "styles": styles, "total": total})


@router.get("/new")
def new_form(request: Request, db: Session = Depends(get_db)):
    f = Firearm(record_number=inventory.next_record_number(db))
    return render(request, "firearms/form.html", _form_ctx(db, f))


# Copied by "Duplicate": everything about the firearm itself; not its identity, purchase, sale,
# notes, photos or documents.
NOT_COPIED = {"id", "record_number", "serial_number", "optic_serial", "light_serial", "seller_id",
              "city_state", "date_purchased", "price_paid", "notes", "unique_marks", "prior_owners",
              "is_sold", "sold_to", "sold_date", "sold_price", "created_at", "updated_at"}


@router.get("/{fid}/duplicate")
def duplicate(request: Request, fid: int, db: Session = Depends(get_db)):
    src = db.get(Firearm, fid)
    if not src:
        return redirect("/firearms")
    f = Firearm(record_number=inventory.next_record_number(db), is_sold=False)
    for col in Firearm.__table__.columns:
        if col.name not in NOT_COPIED:
            setattr(f, col.name, getattr(src, col.name))
    ctx = _form_ctx(db, f)
    ctx["copied_from"] = src
    with db.no_autoflush:
        resp = render(request, "firearms/form.html", ctx)
    db.expunge(f) if f in db else None
    return resp


@router.post("/new")
async def create(request: Request, db: Session = Depends(get_db)):
    form = await request.form(max_files=20000, max_fields=20000)
    f = Firearm(is_sold=False, cr_eligible=False)
    errors = _apply_form(f, form)
    if not f.record_number:
        f.record_number = inventory.next_record_number(db)
    if not errors and db.query(Firearm).filter_by(record_number=f.record_number).first():
        errors.append(f"Record number {f.record_number} is already used.")
    if errors:
        with db.no_autoflush:
            resp = render(request, "firearms/form.html", _form_ctx(db, f, errors), status_code=422)
        db.rollback()
        return resp
    dup = _serial_check(db, f, form, request, "/firearms/new")
    if dup:
        return dup
    db.add(f)
    db.flush()
    await _save_uploads(db, f, form, request)
    await _save_slot_uploads(db, f, form, request)
    db.flush()
    # First three photos become the datasheet photos by default.
    for i, p in enumerate(f.photos[:3], start=1):
        p.datasheet_slot = i
    db.commit()
    flash(request, f"Added record {f.record_number}: {f.title}.")
    return redirect(f"/firearms/{f.id}")


@router.get("/{fid}")
def detail(request: Request, fid: int, db: Session = Depends(get_db)):
    f = _get(db, fid)
    by_record = sorted(inventory.light_list(db), key=inventory.sort_key_record)
    ids = [x.id for x in by_record]
    i = ids.index(f.id)
    prev_id = ids[i - 1] if i > 0 else None
    next_id = ids[i + 1] if i < len(ids) - 1 else None
    loose = [a for a in db.query(Accessory).filter(Accessory.firearm_id.is_(None)).all()]
    return render(request, "firearms/detail.html", {
        "f": f, "prev_id": prev_id, "next_id": next_id, "position": i + 1, "count": len(ids),
        "jump": inventory.jump_list(db), "loose_accessories": loose,
        "ds_name": pdf.datasheet_filename(f, False), "ds_name_np": pdf.datasheet_filename(f, True)})


@router.get("/{fid}/edit")
def edit_form(request: Request, fid: int, db: Session = Depends(get_db)):
    f = _get(db, fid)
    return render(request, "firearms/form.html", _form_ctx(db, f))


@router.post("/{fid}/edit")
async def update(request: Request, fid: int, db: Session = Depends(get_db)):
    f = _get(db, fid)
    form = await request.form(max_files=20000, max_fields=20000)
    before = {slot: _slot_desc(f, slot) for slot in ("optic", "light")}
    errors = _apply_form(f, form)
    with db.no_autoflush:
        clash = db.query(Firearm).filter(Firearm.record_number == f.record_number,
                                         Firearm.id != f.id).first()
    if clash:
        errors.append(f"Record number {f.record_number} is already used by {clash.title}.")
    if errors:
        with db.no_autoflush:
            resp = render(request, "firearms/form.html", _form_ctx(db, f, errors), status_code=422)
        db.rollback()
        return resp
    dup = _serial_check(db, f, form, request, f"/firearms/{fid}/edit")
    if dup:
        return dup
    await _save_uploads(db, f, form, request)
    await _save_slot_uploads(db, f, form, request)
    db.flush()
    db.refresh(f)
    from ..services import history
    for slot, was in before.items():
        now = _slot_desc(f, slot)
        if now != was:
            text = (f"Added on {history.firearm_label(f)}'s form: {now}" if not was else
                    f"Removed on {history.firearm_label(f)}'s form (was {was})" if not now else
                    f"Changed on {history.firearm_label(f)}'s form: {was} → {now}")
            history.note(db, text, firearm=f, slot=slot)
    db.commit()
    flash(request, f"Saved record {f.record_number}.")
    return redirect(f"/firearms/{f.id}")


@router.post("/{fid}/sell")
async def sell(request: Request, fid: int, db: Session = Depends(get_db)):
    f = _get(db, fid)
    form = await request.form(max_files=20000, max_fields=20000)
    try:
        sold_date = to_date(form.get("sold_date"))
        sold_price = to_money(form.get("sold_price"))
    except ValueError as e:
        flash(request, str(e), "error")
        return redirect(f"/firearms/{fid}")
    sold_to = s(form.get("sold_to"))
    if not (sold_to and sold_date and sold_price is not None):
        flash(request, "To mark as sold, enter who it was sold to, the sale date, and the sale price.",
              "error")
        return redirect(f"/firearms/{fid}")
    f.is_sold, f.sold_to, f.sold_date, f.sold_price = True, sold_to, sold_date, sold_price
    db.commit()
    flash(request, f"{f.title} marked as sold. It is now left out of reports.")
    return redirect(f"/firearms/{fid}")


@router.post("/{fid}/unsell")
def unsell(request: Request, fid: int, db: Session = Depends(get_db)):
    f = _get(db, fid)
    f.is_sold, f.sold_to, f.sold_date, f.sold_price = False, None, None, None
    db.commit()
    flash(request, f"{f.title} is back in the active inventory.")
    return redirect(f"/firearms/{fid}")


@router.post("/{fid}/delete")
async def delete(request: Request, fid: int, db: Session = Depends(get_db)):
    f = _get(db, fid)
    form = await request.form(max_files=20000, max_fields=20000)
    if (form.get("confirm") or "").strip() != f.record_number:
        flash(request, "Type the record number to confirm deleting.", "error")
        return redirect(f"/firearms/{fid}")
    title, rn = f.title, f.record_number
    own = [p for p in f.slot_photos if not p.photo_id]      # photos of its sight / light (4.6)
    db.delete(f)
    db.commit()
    media.delete_firearm_media(fid)
    media.delete_own_photo_files(own)
    flash(request, f"Deleted record {rn}: {title}.")
    return redirect("/firearms")


@router.post("/{fid}/accessories")
async def link_accessory(request: Request, fid: int, db: Session = Depends(get_db)):
    f = _get(db, fid)
    form = await request.form(max_files=20000, max_fields=20000)
    acc = db.get(Accessory, to_int(form.get("accessory_id")) or 0)
    if acc:
        acc.firearm_id = f.id
        db.commit()
    return redirect(f"/firearms/{fid}#accessories")


@router.post("/{fid}/accessories/{aid}/unlink")
def unlink_accessory(fid: int, aid: int, db: Session = Depends(get_db)):
    acc = db.get(Accessory, aid)
    if acc and acc.firearm_id == fid:
        acc.firearm_id = None
        db.commit()
    return redirect(f"/firearms/{fid}#accessories")

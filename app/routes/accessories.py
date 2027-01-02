from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..db import get_db
from ..lookups import ordered
from ..crypto import is_unreadable
from ..services import history
from ..models import Accessory, AccessoryCategory, Location
from ..services import inventory
from ..web import confirm_duplicates, flash, redirect, render, s, to_int, to_money

router = APIRouter(prefix="/accessories")


def _apply(a: Accessory, form) -> None:
    a.name = s(form.get("name")) or "Accessory"
    a.category_id = to_int(form.get("category_id"))
    a.manufacturer = s(form.get("manufacturer"))
    a.model = s(form.get("model"))
    serial = s(form.get("serial_number"))
    if not is_unreadable(serial):
        a.serial_number = serial
    a.cost = to_money(form.get("cost"))
    a.quantity = _qty(form.get("quantity"))
    if a.serial_number and a.quantity > 1:
        raise ValueError("An item with a serial number must have a quantity of 1. "
                         "To add several, tick “Add as separate items”.")
    a.location_id = to_int(form.get("location_id"))
    a.firearm_id = to_int(form.get("firearm_id"))
    a.notes = s(form.get("notes"))


def _qty(value) -> int:
    text = (s(value) or "1").replace(",", "")
    if not text.isdigit() or not (1 <= int(text) <= 10000):
        raise ValueError("Quantity must be a whole number from 1 to 10,000.")
    return int(text)


def _serial_check(db: Session, a: Accessory, form, request: Request, action: str):
    if form.get("confirm_duplicates") == "1" or not a.serial_number:
        return None
    from ..services.serials import SerialEntry, conflicts
    with db.no_autoflush:
        pairs = conflicts(db, [SerialEntry(("accessories", a.id, "serial_number"), "Accessory serial",
                                           a.serial_number, a.manufacturer or "",
                                           f"Accessory “{a.name}”", "")])
    if not pairs:
        return None
    resp = confirm_duplicates(request, form, pairs, action)
    db.rollback()
    return resp


def _ctx(db: Session) -> dict:
    return {"locations": ordered(db, Location, active_only=True),
            "categories": ordered(db, AccessoryCategory, active_only=True),
            "firearms": inventory.jump_list(db)}


@router.get("")
def list_view(request: Request, edit: int = 0, show: str = "all", category: str = "",
              firearm: str = "", location: str = "", q: str = "", db: Session = Depends(get_db)):
    from decimal import Decimal
    terms = [t for t in q.lower().split() if t]
    items, mounted, all_items, all_mounted = inventory.filter_accessories(db, show, category, firearm, location, q)
    totals = {"separate": sum((a.line_cost or Decimal(0)) for a in items),
              "mounted": sum((m["cost"] or Decimal(0)) for m in mounted)}
    filtered = bool(category or firearm or location or show != "all" or terms)
    # one list, alphabetical by name (then firearm), whatever kind of row
    rows = [("a", a) for a in items] + [("m", m) for m in mounted]
    rows.sort(key=lambda r: ((r[1].name if r[0] == "a" else r[1]["name"]).lower(),
                             (r[1].firearm.title if r[0] == "a" and r[1].firearm else
                              r[1]["firearm"].title if r[0] == "m" else "").lower()))
    from ..paging import paginate
    pager = paginate(request, rows)
    return render(request, "accessories/list.html", {
        "rows": pager["items"], "pager": pager, "items": items, "mounted": mounted,
        "item_count": sum(a.qty for a in items) + len(mounted),
        "counts": {"separate": len(all_items), "mounted": len(all_mounted),
                   "shown": len(items) + len(mounted)},
        "totals": totals, "show": show, "edit": edit,
        "f_category": category, "f_firearm": firearm, "f_location": location, "filtered": filtered, "q": q,
        "report_query": urlencode({k: v for k, v in (("show", show), ("category", category), ("firearm", firearm),
                                                    ("location", location), ("q", q)) if v and v != "all"}),
        "filter_label": inventory.accessories_filter_label(db, show, category, firearm, location, q),
        "acc_categories": inventory.accessory_report_categories(db),
        "acc_fname": __import__("app.services.pdf", fromlist=["x"]).accessories_filename,
        "back_url": str(request.url.path) + (("?" + request.url.query) if request.url.query else ""),
        **_ctx(db)})


@router.post("")
async def create(request: Request, db: Session = Depends(get_db)):
    form = await request.form(max_files=20000, max_fields=20000)
    a = Accessory()
    separate = form.get("separate") == "on"
    try:
        if separate:
            count = _qty(form.get("quantity"))
            form = _with(form, quantity="1")
        _apply(a, form)
    except ValueError as e:
        flash(request, str(e), "error")
        return redirect("/accessories")
    dup = _serial_check(db, a, form, request, "/accessories")
    if dup:
        return dup
    db.add(a)
    extra = 0
    made = [a]
    if separate and count > 1:
        for _ in range(count - 1):     # copies without the serial number – fill each in with Edit
            c = Accessory(name=a.name, category_id=a.category_id, manufacturer=a.manufacturer,
                          model=a.model, cost=a.cost, quantity=1, location_id=a.location_id,
                          firearm_id=a.firearm_id, notes=a.notes)
            db.add(c)
            made.append(c)
            extra += 1
    db.flush()
    for x in made:
        db.refresh(x)
        history.note(db, f"Added{f' ({x.qty})' if x.qty > 1 else ''} – at {history.where_accessory(x)}", accessory=x)
    from .accessory_photos import Owner, save_uploads
    photos = await save_uploads(Owner(db, accessory=a), form, request)   # 4.6: photos when adding
    db.commit()
    if extra:
        flash(request, f"Added {extra + 1} separate {a.name} items."
              + (" The serial number went on the first one – use Edit to add the others’." if a.serial_number else ""))
    else:
        flash(request, f"Added {a.name}" + (f" × {a.quantity}" if a.quantity > 1 else "")
              + (f" with {photos} photo{'s' if photos != 1 else ''}." if photos else "."))
    if extra and photos:
        flash(request, "The photos went on the first one – open the others to add theirs.", "info")
    back = s(form.get("back"))
    return redirect(back if back and back.startswith("/") else "/accessories")


@router.post("/mounted/{fid}/{slot}")
async def mounted_category(request: Request, fid: int, slot: str, db: Session = Depends(get_db)):
    """Category for the sight/scope (slot=optic) or light/laser (slot=light) on a firearm."""
    from ..models import Firearm
    f = db.get(Firearm, fid)
    if not f or slot not in ("optic", "light"):
        raise HTTPException(404)
    form = await request.form()
    setattr(f, f"{slot}_category_id", to_int(form.get("category_id")))
    db.commit()
    back = s(form.get("back"))
    return redirect(back if back and back.startswith("/accessories") else "/accessories")


@router.post("/{aid}/category")
async def accessory_category(request: Request, aid: int, db: Session = Depends(get_db)):
    """Category picked straight from the list (saved as soon as it's picked)."""
    a = db.get(Accessory, aid)
    if not a:
        raise HTTPException(404)
    form = await request.form()
    a.category_id = to_int(form.get("category_id"))
    db.commit()
    return redirect(_safe_back(s(form.get("back"))) + f"#acc-{aid}")


SLOTS = {"optic": "Sight / Scope", "light": "Light / Laser"}


def _mounted_ctx(db: Session, f, slot: str) -> dict:
    from ..models import LightManufacturer, LightModel, OpticManufacturer, OpticModel, SightType
    if slot == "optic":
        return {"mfrs": ordered(db, OpticManufacturer, active_only=True),
                "models": ordered(db, OpticModel, active_only=True, include_id=f.optic_model_id),
                "sight_types": ordered(db, SightType, active_only=True, include_id=f.sight_type_id),
                "model_id": f.optic_model_id, "serial": f.optic_serial, "cost": f.optic_cost,
                "category_id": f.optic_category_id, "slug": "optic-models", "mfr_slug": "optic-manufacturers"}
    return {"mfrs": ordered(db, LightManufacturer, active_only=True),
            "models": ordered(db, LightModel, active_only=True, include_id=f.light_model_id),
            "sight_types": [], "model_id": f.light_model_id, "serial": f.light_serial, "cost": f.light_cost,
            "category_id": f.light_category_id, "slug": "light-models", "mfr_slug": "light-manufacturers"}


@router.get("/mounted/{fid}/{slot}/edit")
def mounted_edit_form(request: Request, fid: int, slot: str, back: str = "", db: Session = Depends(get_db)):
    from ..models import Firearm
    f = db.get(Firearm, fid)
    if not f or slot not in SLOTS:
        raise HTTPException(404)
    return render(request, "accessories/edit_mounted.html", {
        "f": f, "slot": slot, "kind": SLOTS[slot], "back_url": _safe_back(back),
        "name": getattr(f, f"{slot}_name") or "", "location_id": getattr(f, f"{slot}_location_id"),
        "history": history.for_mounted(db, fid, slot),
        "notes": getattr(f, f"{slot}_notes") or "",
        "locations": ordered(db, Location, active_only=True, include_id=getattr(f, f"{slot}_location_id")),
        "categories": ordered(db, AccessoryCategory, active_only=True), **_mounted_ctx(db, f, slot),
        **_photo_panel(db, f=f, slot=slot, page=request)})


@router.post("/mounted/{fid}/{slot}/edit")
async def mounted_edit_save(request: Request, fid: int, slot: str, db: Session = Depends(get_db)):
    from ..crypto import is_unreadable as _unreadable
    from ..models import Firearm
    from .firearms import _serial_check as firearm_serial_check
    f = db.get(Firearm, fid)
    if not f or slot not in SLOTS:
        raise HTTPException(404)
    form = await request.form()
    try:
        cost = to_money(form.get("cost"))
    except ValueError as e:
        flash(request, str(e), "error")
        return redirect(f"/accessories/mounted/{fid}/{slot}/edit?back={_safe_back(s(form.get('back')))}")
    serial = s(form.get("serial"))
    was = history.where_mounted(f, slot)
    setattr(f, f"{slot}_name", s(form.get("name")))
    setattr(f, f"{slot}_location_id", to_int(form.get("location_id")))
    setattr(f, f"{slot}_notes", s(form.get("notes")))
    setattr(f, f"{slot}_category_id", to_int(form.get("category_id")))
    setattr(f, f"{slot}_model_id", to_int(form.get("model_id")))
    if not _unreadable(serial):
        setattr(f, f"{slot}_serial", serial)
    setattr(f, f"{slot}_cost", cost)
    if slot == "optic":
        f.sight_type_id = to_int(form.get("sight_type_id"))
    dup = firearm_serial_check(db, f, form, request, f"/accessories/mounted/{fid}/{slot}/edit")
    if dup:
        return dup
    db.flush()
    db.refresh(f)
    if history.where_mounted(f, slot) != was:
        history.note(db, f"Moved from {was} to {history.where_mounted(f, slot)}", firearm=f, slot=slot)
    db.commit()
    flash(request, f"Saved the {SLOTS[slot].lower()} on {f.title} ({f.record_number}).")
    back = _safe_back(s(form.get("back")))
    return redirect(back + (f"#m-{slot}-{fid}" if back.startswith("/accessories") else ""))


# ---------------------------------------------------------------- swap: firearm <-> storage
@router.get("/mounted/{fid}/{slot}/to-storage")
def to_storage_form(request: Request, fid: int, slot: str, back: str = "", db: Session = Depends(get_db)):
    from ..models import Firearm
    f = db.get(Firearm, fid)
    if not f or slot not in SLOTS:
        raise HTTPException(404)
    return render(request, "accessories/to_storage.html", {
        "f": f, "slot": slot, "kind": SLOTS[slot], "back_url": _safe_back(back),
        "name": getattr(f, f"{slot}_name") or SLOTS[slot],
        "locations": ordered(db, Location, active_only=True)})


@router.post("/mounted/{fid}/{slot}/to-storage")
async def to_storage_save(request: Request, fid: int, slot: str, db: Session = Depends(get_db)):
    from ..audit import log_event
    from ..models import Firearm
    f = db.get(Firearm, fid)
    if not f or slot not in SLOTS:
        raise HTTPException(404)
    form = await request.form()
    a = history.move_to_storage(db, f, slot, to_int(form.get("location_id")))
    log_event(db, "to-storage", f"{a.name} taken off {history.firearm_label(f)} and moved to storage")
    db.commit()
    flash(request, f"{a.name} is now in storage as an accessory. {f.title} has no {history.SLOT_NAMES[slot]} now.")
    return redirect(f"/accessories#acc-{a.id}")


@router.get("/{aid}/install")
def install_form(request: Request, aid: int, back: str = "", db: Session = Depends(get_db)):
    from ..models import SightType
    a = db.get(Accessory, aid)
    if not a:
        raise HTTPException(404)
    cat = (a.category_name or "").lower()
    if a.category and (a.category.is_light or a.category.is_sight):     # 4.8: the category's boxes
        guess = "light" if a.category.is_light else "optic"
    else:
        guess = "light" if any(w in cat + " " + a.name.lower() for w in ("light", "laser")) else "optic"
    return render(request, "accessories/install.html", {
        "a": a, "back_url": _safe_back(back), "guess": guess,
        "sight_types": ordered(db, SightType, active_only=True),
        "locations": ordered(db, Location, active_only=True), **_ctx(db)})


@router.post("/{aid}/install")
async def install_save(request: Request, aid: int, db: Session = Depends(get_db)):
    from ..audit import log_event
    from ..models import Firearm
    a = db.get(Accessory, aid)
    if not a:
        raise HTTPException(404)
    form = await request.form()
    f = db.get(Firearm, to_int(form.get("firearm_id")) or 0)
    slot = s(form.get("slot"))
    if not f or slot not in SLOTS:
        flash(request, "Choose a firearm and whether it's the sight/scope or the light/laser.", "error")
        return redirect(f"/accessories/{aid}/install")
    name = a.name
    replaced = history.install(db, a, f, slot, sight_type_id=to_int(form.get("sight_type_id")),
                               manufacturer=s(form.get("manufacturer")), model=s(form.get("model")),
                               old_to_location_id=to_int(form.get("old_location_id")))
    log_event(db, "install", f"{name} installed on {history.firearm_label(f)} as its {history.SLOT_NAMES[slot]}")
    db.commit()
    msg = f"{name} is now the {history.SLOT_NAMES[slot]} on {f.title}."
    if replaced:
        msg += f" The one it replaced ({replaced.name}) is in storage as an accessory."
    flash(request, msg)
    return redirect(f"/firearms/{f.id}")


def _with(form, **changes):
    """Copy of a submitted form with some values replaced."""
    from starlette.datastructures import FormData
    items = [(k, v) for k, v in form.multi_items() if k not in changes] + list(changes.items())
    return FormData(items)


@router.get("/{aid}/split")
def split_form(request: Request, aid: int, back: str = "", db: Session = Depends(get_db)):
    a = db.get(Accessory, aid)
    if not a:
        raise HTTPException(404)
    if a.qty < 2:
        flash(request, "Only items with a quantity of 2 or more can be split.", "error")
        return redirect(_safe_back(back))
    return render(request, "accessories/split.html", {"a": a, "back_url": _safe_back(back), **_ctx(db)})


@router.post("/{aid}/split")
async def split_save(request: Request, aid: int, db: Session = Depends(get_db)):
    from ..audit import log_event
    a = db.get(Accessory, aid)
    if not a:
        raise HTTPException(404)
    form = await request.form()
    back = _safe_back(s(form.get("back")))
    try:
        n = _qty(form.get("count"))
    except ValueError as e:
        flash(request, str(e), "error")
        return redirect(f"/accessories/{aid}/split?back={back}")
    if n >= a.qty:
        flash(request, f"Move fewer than {a.qty} – the rest stay on this row.", "error")
        return redirect(f"/accessories/{aid}/split?back={back}")
    new = Accessory(name=a.name, category_id=a.category_id, manufacturer=a.manufacturer, model=a.model,
                    cost=a.cost, quantity=n, location_id=to_int(form.get("location_id")),
                    firearm_id=to_int(form.get("firearm_id")), notes=a.notes)
    a.quantity = a.qty - n
    db.add(new)
    db.flush()
    db.refresh(new)
    history.copy_history(db, a.id, new)
    history.note(db, f"Split: {n} moved to {history.where_accessory(new)} ({a.quantity} left here)", accessory=a)
    history.note(db, f"Split off {n} from the row at {history.where_accessory(a)} – now at {history.where_accessory(new)}",
                 accessory=new)
    log_event(db, "split", f"Split {n} of {a.name} into a new row (#{new.id}); {a.quantity} left on #{a.id}")
    db.commit()
    where = new.firearm.title if new.firearm else (new.location.name if new.location else "a new row")
    flash(request, f"Moved {n} × {a.name} to {where}. {a.quantity} left on the original row.")
    return redirect(back + (f"#acc-{new.id}" if back.startswith("/accessories") else "#accessories"))


def _safe_back(back: str) -> str:
    return back if back and back.startswith(("/accessories", "/firearms/", "/search")) else "/accessories"


@router.get("/{aid}/edit")
def edit_form(request: Request, aid: int, back: str = "", db: Session = Depends(get_db)):
    a = db.get(Accessory, aid)
    if not a:
        raise HTTPException(404)
    return render(request, "accessories/edit.html", {"a": a, "back_url": _safe_back(back),
                                                     "history": history.for_accessory(db, aid), **_ctx(db),
                                                     **_photo_panel(db, a=a, page=request)})


def _photo_panel(db: Session, a=None, f=None, slot: str = "", page: Request = None) -> dict:
    """The photo section on an edit screen; after a photo change you come back to the same screen."""
    from .accessory_photos import Owner, photo_panel
    here = str(page.url.path) + (("?" + page.url.query) if page and page.url.query else "")
    return photo_panel(db, Owner(db, accessory=a, firearm=f, slot=slot), back=here)


@router.post("/{aid}")
async def update(request: Request, aid: int, db: Session = Depends(get_db)):
    a = db.get(Accessory, aid)
    if not a:
        raise HTTPException(404)
    form = await request.form(max_files=20000, max_fields=20000)
    was, was_qty = history.where_accessory(a), a.qty
    try:
        _apply(a, form)
    except ValueError as e:
        db.rollback()
        flash(request, str(e), "error")
        return redirect(f"/accessories/{aid}/edit?back={_safe_back(s(form.get('back')))}")
    dup = _serial_check(db, a, form, request, f"/accessories/{aid}")
    if dup:
        return dup
    db.flush()
    db.refresh(a)
    now = history.where_accessory(a)
    if now != was:
        history.note(db, f"Moved from {was} to {now}", accessory=a)
    if a.qty != was_qty:
        history.note(db, f"Quantity changed from {was_qty} to {a.qty}", accessory=a)
    db.commit()
    flash(request, f"Saved {a.name}.")
    back = _safe_back(s(form.get("back")))
    return redirect(back + ("#acc-%d" % aid if back.startswith("/accessories") else "#accessories"))


@router.post("/{aid}/delete")
def delete(request: Request, aid: int, db: Session = Depends(get_db)):
    a = db.get(Accessory, aid)
    if a:
        own = [p for p in a.photos if not p.photo_id]
        db.delete(a)
        db.commit()
        from ..services import media
        media.delete_own_photo_files(own)          # its own photos, wherever they were first stored
        media.delete_accessory_media(aid)          # (a firearm's photos it used stay with the firearm)
        flash(request, "Accessory deleted.")
    return redirect("/accessories")

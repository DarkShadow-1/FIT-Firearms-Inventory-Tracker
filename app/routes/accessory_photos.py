"""The accessory page (4.1): ◀ Prev / Next ▶ and a jump list like the firearm page, its photos (its own,
or photos of a firearm it uses too), the 3 datasheet photos, and its datasheet with or without prices."""
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Accessory, AccessoryPhoto, Firearm, Photo
from ..services import inventory, media, pdf
from ..web import flash, redirect, render, s, to_int

router = APIRouter(prefix="/accessories")


def _acc(db: Session, aid: int) -> Accessory:
    a = db.get(Accessory, aid)
    if not a:
        raise HTTPException(404)
    return a


def _aphoto(db: Session, aid: int, apid: int) -> AccessoryPhoto:
    p = db.get(AccessoryPhoto, apid)
    if not p or p.accessory_id != aid:
        raise HTTPException(404)
    return p


def accessory_order(db: Session) -> list[Accessory]:
    """Every separate accessory, A–Z by name (as on the Accessories page); Prev / Next follow this."""
    return sorted(db.query(Accessory).all(), key=lambda a: ((a.name or "").lower(), a.id))


def _fill_slots(a: Accessory) -> None:
    used = {p.datasheet_slot for p in a.photos if p.datasheet_slot}
    free = [n for n in (1, 2, 3) if n not in used]
    for p in a.photos:
        if not free:
            break
        if p.datasheet_slot is None:
            p.datasheet_slot = free.pop(0)


@router.get("/{aid}")
def detail(request: Request, aid: int, db: Session = Depends(get_db)):
    a = _acc(db, aid)
    order = accessory_order(db)
    ids = [x.id for x in order]
    i = ids.index(a.id)
    used = {p.photo_id for p in a.photos if p.photo_id}
    # Firearm photos it can use: its own firearm's first, then every other firearm's
    pick = []
    firearms = sorted((f for f in db.query(Firearm).all() if f.photos), key=inventory.sort_key_inventory)
    firearms.sort(key=lambda f: f.id != a.firearm_id)
    for f in firearms:
        ph = [p for p in f.photos if p.id not in used]
        if ph:
            pick.append((f, ph))
    from ..services import history
    return render(request, "accessories/detail.html", {
        "a": a, "position": i + 1, "count": len(ids),
        "prev_id": ids[i - 1] if i > 0 else None, "next_id": ids[i + 1] if i < len(ids) - 1 else None,
        "jump": order, "pick": pick, "history": history.for_accessory(db, aid),
        "ds_name": pdf.accessory_filename(a, False), "ds_name_np": pdf.accessory_filename(a, True)})


@router.post("/{aid}/photos")
async def upload(request: Request, aid: int, db: Session = Depends(get_db)):
    a = _acc(db, aid)
    form = await request.form(max_files=20000, max_fields=20000)
    added = 0
    for up in form.getlist("photos"):
        if getattr(up, "filename", None):
            try:
                db.add(media.save_accessory_photo(a, up.filename, await up.read()))
                added += 1
            except media.PhotoError as e:
                flash(request, str(e), "warn")
    db.flush()
    db.refresh(a)
    _fill_slots(a)
    db.commit()
    if added:
        flash(request, f"Uploaded {added} photo{'s' if added != 1 else ''}.")
    return redirect(f"/accessories/{aid}#photos")


@router.post("/{aid}/photos/use")
async def use_firearm_photos(request: Request, aid: int, db: Session = Depends(get_db)):
    """Use photos already on a firearm for this accessory too (the same files, not copies)."""
    a = _acc(db, aid)
    form = await request.form(max_fields=20000)
    have = {p.photo_id for p in a.photos if p.photo_id}
    added = 0
    for raw in form.getlist("photo_ids"):
        pid = to_int(raw)
        if pid and pid not in have and db.get(Photo, pid):
            db.add(AccessoryPhoto(accessory_id=a.id, photo_id=pid))
            have.add(pid)
            added += 1
    db.flush()
    db.refresh(a)
    _fill_slots(a)
    db.commit()
    flash(request, f"Added {added} photo{'s' if added != 1 else ''} from the firearm." if added
          else "Tick the photos to use first.", "ok" if added else "warn")
    return redirect(f"/accessories/{aid}#photos")


@router.post("/{aid}/photos/{apid}")
async def update_photo(request: Request, aid: int, apid: int, db: Session = Depends(get_db)):
    p = _aphoto(db, aid, apid)
    form = await request.form()
    if not p.borrowed:
        p.own_caption = s(form.get("caption"))
    slot = to_int(form.get("slot"))
    slot = slot if slot in (1, 2, 3) else None
    if slot != p.datasheet_slot:
        if slot:
            other = db.query(AccessoryPhoto).filter(AccessoryPhoto.accessory_id == aid,
                                                    AccessoryPhoto.datasheet_slot == slot,
                                                    AccessoryPhoto.id != p.id).first()
            if other:
                other.datasheet_slot = None
                db.flush()
        p.datasheet_slot = slot
    db.commit()
    return redirect(f"/accessories/{aid}#photos")


@router.post("/{aid}/photos/{apid}/rotate")
async def rotate(request: Request, aid: int, apid: int, db: Session = Depends(get_db)):
    p = _aphoto(db, aid, apid)
    form = await request.form()
    target = p.photo if p.borrowed else p        # a firearm's photo turns on the firearm too
    try:
        media.rotate_photo(target, clockwise=form.get("dir") != "left")
    except Exception as exc:  # noqa: BLE001
        flash(request, f"Could not turn the photo: {exc}", "error")
        return redirect(f"/accessories/{aid}#aphoto-{apid}")
    db.commit()
    if request.headers.get("x-requested-with") == "fetch":
        return JSONResponse({"thumb": f"/media/{p.thumb_path}", "full": f"/media/{p.display_path}",
                             "original": f"/media/{p.path}"})
    return redirect(f"/accessories/{aid}#aphoto-{apid}")


@router.post("/{aid}/datasheet-photos")
async def datasheet_photos(request: Request, aid: int, db: Session = Depends(get_db)):
    """Datasheet Photo 1, 2, 3 in one go (from dragging photos into the boxes)."""
    form = await request.form()
    wanted = [to_int(form.get(f"slot{n}")) for n in (1, 2, 3)]
    photos = {p.id: p for p in db.query(AccessoryPhoto).filter(AccessoryPhoto.accessory_id == aid)}
    for p in photos.values():
        p.datasheet_slot = None
    db.flush()
    seen = set()
    for n, pid in enumerate(wanted, start=1):
        if pid in photos and pid not in seen:
            photos[pid].datasheet_slot = n
            seen.add(pid)
    db.commit()
    if request.headers.get("x-requested-with") == "fetch":
        return JSONResponse({"ok": True})
    flash(request, "Datasheet photos saved.")
    return redirect(f"/accessories/{aid}#photos")


@router.post("/{aid}/photos/{apid}/delete")
def delete_photo(request: Request, aid: int, apid: int, db: Session = Depends(get_db)):
    """Its own photo: deleted. A firearm's photo: only taken off the accessory (the firearm keeps it)."""
    p = _aphoto(db, aid, apid)
    borrowed = p.borrowed
    if not borrowed:
        media.delete_photo_files(p)
    db.delete(p)
    db.commit()
    flash(request, "Photo taken off this accessory – the firearm still has it." if borrowed else "Photo deleted.")
    return redirect(f"/accessories/{aid}#photos")

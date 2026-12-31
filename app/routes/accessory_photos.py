"""Accessory photos (4.1; 4.6: also for a firearm's sight/scope and light/laser).

The accessory page has ◀ Prev / Next ▶ and a jump list like the firearm page, its photos (its own, or
photos of a firearm it uses too), the 3 datasheet photos, and its datasheet with or without prices.

The same photo tools work for two owners:
  * a separate accessory          – /accessories/{aid}/photos…
  * a firearm's sight / light     – /accessories/mounted/{fid}/{slot}/photos…
and the photos move with the item when it's installed on a firearm or moved to storage."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Accessory, AccessoryPhoto, Firearm, Photo, datasheet_list
from ..services import inventory, media, pdf
from ..web import flash, redirect, render, s, safe_path, to_int

router = APIRouter(prefix="/accessories")
SLOTS = ("optic", "light")


class Owner:
    """Whose photos these are: a separate accessory, or a firearm's sight/scope or light/laser."""

    def __init__(self, db: Session, accessory: Optional[Accessory] = None,
                 firearm: Optional[Firearm] = None, slot: str = ""):
        self.db, self.accessory, self.firearm, self.slot = db, accessory, firearm, slot

    @property
    def photos(self) -> list[AccessoryPhoto]:
        if self.accessory:
            return list(self.accessory.photos)
        return self.firearm.mounted_photos(self.slot)

    def query(self):
        q = self.db.query(AccessoryPhoto)
        if self.accessory:
            return q.filter(AccessoryPhoto.accessory_id == self.accessory.id)
        return q.filter(AccessoryPhoto.firearm_id == self.firearm.id, AccessoryPhoto.slot == self.slot)

    def owns(self, p: AccessoryPhoto) -> bool:
        if self.accessory:
            return p.accessory_id == self.accessory.id
        return p.firearm_id == self.firearm.id and p.slot == self.slot

    @property
    def base(self) -> str:
        if self.accessory:
            return f"/accessories/{self.accessory.id}"
        return f"/accessories/mounted/{self.firearm.id}/{self.slot}"

    @property
    def page(self) -> str:
        return self.base if self.accessory else f"{self.base}/edit"

    @property
    def own_firearm_id(self) -> Optional[int]:
        return self.accessory.firearm_id if self.accessory else self.firearm.id

    def new_photo(self, filename: str, data: bytes) -> AccessoryPhoto:
        if self.accessory:
            return media.save_accessory_photo(self.accessory, filename, data)
        return media.save_slot_photo(self.firearm, self.slot, filename, data)

    def link(self, photo_id: int) -> AccessoryPhoto:
        if self.accessory:
            return AccessoryPhoto(accessory_id=self.accessory.id, photo_id=photo_id)
        return AccessoryPhoto(firearm_id=self.firearm.id, slot=self.slot, photo_id=photo_id)

    def refresh(self) -> None:
        self.db.flush()
        if self.accessory:
            self.db.refresh(self.accessory)
        else:
            self.db.expire(self.firearm, ["slot_photos"])


def _acc(db: Session, aid: int) -> Accessory:
    a = db.get(Accessory, aid)
    if not a:
        raise HTTPException(404)
    return a


def acc_owner(db: Session, aid: int) -> Owner:
    return Owner(db, accessory=_acc(db, aid))


def slot_owner(db: Session, fid: int, slot: str) -> Owner:
    f = db.get(Firearm, fid)
    if not f or slot not in SLOTS:
        raise HTTPException(404)
    return Owner(db, firearm=f, slot=slot)


def accessory_order(db: Session) -> list[Accessory]:
    """Every separate accessory, A–Z by name (as on the Accessories page); Prev / Next follow this."""
    return sorted(db.query(Accessory).all(), key=lambda a: ((a.name or "").lower(), a.id))


def fill_slots(photos) -> None:
    """Photos without a datasheet place take the free ones, in order (Photo 1 = the list thumbnail)."""
    used = {p.datasheet_slot for p in photos if p.datasheet_slot}
    free = [n for n in (1, 2, 3) if n not in used]
    for p in photos:
        if not free:
            break
        if p.datasheet_slot is None:
            p.datasheet_slot = free.pop(0)


def photo_panel(db: Session, owner: Owner, back: str = "") -> dict:
    """What the photo section (accessories/_photos.html) needs: the photos, the datasheet boxes, and the
    firearm photos it can use as well (its own firearm's first)."""
    photos = owner.photos
    used = {p.photo_id for p in photos if p.photo_id}
    pick = []
    firearms = sorted((f for f in db.query(Firearm).all() if f.photos), key=inventory.sort_key_inventory)
    firearms.sort(key=lambda f: f.id != owner.own_firearm_id)
    for f in firearms:
        ph = [p for p in f.photos if p.id not in used]
        if ph:
            pick.append((f, ph))
    return {"ph_base": owner.base, "ph_photos": photos, "ph_ds": datasheet_list(photos), "ph_pick": pick,
            "ph_back": back or owner.page, "ph_own_fa": owner.own_firearm_id}


async def save_uploads(owner: Owner, form, request: Request, field: str = "photos") -> int:
    """Store the photos uploaded in a form for this owner; returns how many."""
    added = 0
    for up in form.getlist(field):
        if getattr(up, "filename", None):
            try:
                owner.db.add(owner.new_photo(up.filename, await up.read()))
                added += 1
            except media.PhotoError as e:
                flash(request, str(e), "warn")
    if added:
        owner.refresh()
        fill_slots(owner.photos)
    return added


def _back(form, owner: Owner, anchor: str = "photos") -> str:
    b = safe_path(str(form.get("back") or ""), owner.page).split("#")[0]
    return f"{b}#{anchor}"


# ------------------------------------------------------------------ the accessory page
@router.get("/{aid:int}")
def detail(request: Request, aid: int, db: Session = Depends(get_db)):
    a = _acc(db, aid)
    order = accessory_order(db)
    ids = [x.id for x in order]
    i = ids.index(a.id)
    from ..services import history
    return render(request, "accessories/detail.html", {
        "a": a, "position": i + 1, "count": len(ids),
        "prev_id": ids[i - 1] if i > 0 else None, "next_id": ids[i + 1] if i < len(ids) - 1 else None,
        "jump": order, "history": history.for_accessory(db, aid),
        "ds_name": pdf.accessory_filename(a, False), "ds_name_np": pdf.accessory_filename(a, True),
        **photo_panel(db, Owner(db, accessory=a))})


# ------------------------------------------------------------------ the photo tools (both owners)
async def _upload(request: Request, owner: Owner):
    form = await request.form(max_files=20000, max_fields=20000)
    added = await save_uploads(owner, form, request)
    owner.db.commit()
    if added:
        flash(request, f"Uploaded {added} photo{'s' if added != 1 else ''}.")
    return redirect(_back(form, owner))


async def _use(request: Request, owner: Owner):
    """Use photos already on a firearm too (the same files, not copies)."""
    db = owner.db
    form = await request.form(max_fields=20000)
    have = {p.photo_id for p in owner.photos if p.photo_id}
    added = 0
    for raw in form.getlist("photo_ids"):
        pid = to_int(raw)
        if pid and pid not in have and db.get(Photo, pid):
            db.add(owner.link(pid))
            have.add(pid)
            added += 1
    owner.refresh()
    fill_slots(owner.photos)
    db.commit()
    flash(request, f"Added {added} photo{'s' if added != 1 else ''} from the firearm." if added
          else "Tick the photos to use first.", "ok" if added else "warn")
    return redirect(_back(form, owner))


def _photo(owner: Owner, apid: int) -> AccessoryPhoto:
    p = owner.db.get(AccessoryPhoto, apid)
    if not p or not owner.owns(p):
        raise HTTPException(404)
    return p


async def _update(request: Request, owner: Owner, apid: int):
    p = _photo(owner, apid)
    form = await request.form()
    if not p.borrowed:
        p.own_caption = s(form.get("caption"))
    slot = to_int(form.get("slot"))
    slot = slot if slot in (1, 2, 3) else None
    if slot != p.datasheet_slot:
        if slot:
            for other in owner.query().filter(AccessoryPhoto.datasheet_slot == slot, AccessoryPhoto.id != p.id):
                other.datasheet_slot = None
            owner.db.flush()
        p.datasheet_slot = slot
    owner.db.commit()
    return redirect(_back(form, owner))


async def _rotate(request: Request, owner: Owner, apid: int):
    p = _photo(owner, apid)
    form = await request.form()
    target = p.photo if p.borrowed else p        # a firearm's photo turns on the firearm too
    try:
        media.rotate_photo(target, clockwise=form.get("dir") != "left")
    except Exception as exc:  # noqa: BLE001
        flash(request, f"Could not turn the photo: {exc}", "error")
        return redirect(_back(form, owner, f"aphoto-{apid}"))
    owner.db.commit()
    if request.headers.get("x-requested-with") == "fetch":
        return JSONResponse({"thumb": f"/media/{p.thumb_path}", "full": f"/media/{p.display_path}",
                             "original": f"/media/{p.path}"})
    return redirect(_back(form, owner, f"aphoto-{apid}"))


async def _datasheet(request: Request, owner: Owner):
    """Datasheet Photo 1, 2, 3 in one go (from dragging photos into the boxes)."""
    form = await request.form()
    wanted = [to_int(form.get(f"slot{n}")) for n in (1, 2, 3)]
    photos = {p.id: p for p in owner.query()}
    for p in photos.values():
        p.datasheet_slot = None
    owner.db.flush()
    seen = set()
    for n, pid in enumerate(wanted, start=1):
        if pid in photos and pid not in seen:
            photos[pid].datasheet_slot = n
            seen.add(pid)
    owner.db.commit()
    if request.headers.get("x-requested-with") == "fetch":
        return JSONResponse({"ok": True})
    flash(request, "Datasheet photos saved.")
    return redirect(_back(form, owner))


async def _delete(request: Request, owner: Owner, apid: int):
    """Its own photo: deleted. A firearm's photo: only taken off here (the firearm keeps it)."""
    p = _photo(owner, apid)
    form = await request.form()
    borrowed = p.borrowed
    if not borrowed:
        media.delete_photo_files(p)
    owner.db.delete(p)
    owner.db.commit()
    flash(request, "Photo taken off – the firearm still has it." if borrowed else "Photo deleted.")
    return redirect(_back(form, owner))


# a firearm's sight / scope or light / laser (declared first: more specific paths)
@router.post("/mounted/{fid:int}/{slot}/photos")
async def slot_upload(request: Request, fid: int, slot: str, db: Session = Depends(get_db)):
    return await _upload(request, slot_owner(db, fid, slot))


@router.post("/mounted/{fid:int}/{slot}/photos/use")
async def slot_use(request: Request, fid: int, slot: str, db: Session = Depends(get_db)):
    return await _use(request, slot_owner(db, fid, slot))


@router.post("/mounted/{fid:int}/{slot}/photos/{apid:int}")
async def slot_update(request: Request, fid: int, slot: str, apid: int, db: Session = Depends(get_db)):
    return await _update(request, slot_owner(db, fid, slot), apid)


@router.post("/mounted/{fid:int}/{slot}/photos/{apid:int}/rotate")
async def slot_rotate(request: Request, fid: int, slot: str, apid: int, db: Session = Depends(get_db)):
    return await _rotate(request, slot_owner(db, fid, slot), apid)


@router.post("/mounted/{fid:int}/{slot}/datasheet-photos")
async def slot_datasheet(request: Request, fid: int, slot: str, db: Session = Depends(get_db)):
    return await _datasheet(request, slot_owner(db, fid, slot))


@router.post("/mounted/{fid:int}/{slot}/photos/{apid:int}/delete")
async def slot_delete(request: Request, fid: int, slot: str, apid: int, db: Session = Depends(get_db)):
    return await _delete(request, slot_owner(db, fid, slot), apid)


# a separate accessory
@router.post("/{aid:int}/photos")
async def upload(request: Request, aid: int, db: Session = Depends(get_db)):
    return await _upload(request, acc_owner(db, aid))


@router.post("/{aid:int}/photos/use")
async def use_firearm_photos(request: Request, aid: int, db: Session = Depends(get_db)):
    return await _use(request, acc_owner(db, aid))


@router.post("/{aid:int}/photos/{apid:int}")
async def update_photo(request: Request, aid: int, apid: int, db: Session = Depends(get_db)):
    return await _update(request, acc_owner(db, aid), apid)


@router.post("/{aid:int}/photos/{apid:int}/rotate")
async def rotate(request: Request, aid: int, apid: int, db: Session = Depends(get_db)):
    return await _rotate(request, acc_owner(db, aid), apid)


@router.post("/{aid:int}/datasheet-photos")
async def datasheet_photos(request: Request, aid: int, db: Session = Depends(get_db)):
    return await _datasheet(request, acc_owner(db, aid))


@router.post("/{aid:int}/photos/{apid:int}/delete")
async def delete_photo(request: Request, aid: int, apid: int, db: Session = Depends(get_db)):
    return await _delete(request, acc_owner(db, aid), apid)

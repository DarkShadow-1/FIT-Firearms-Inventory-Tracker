import mimetypes
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Document, Firearm, Photo
from ..services import media
from ..web import flash, redirect, s, to_int

router = APIRouter(prefix="/firearms/{fid}")
media_router = APIRouter()


def _file_response(path: Path, filename: str = "", attachment: bool = False) -> Response:
    """A stored photo or document, decrypted. Not cached by the browser (it would keep a plain copy)."""
    try:
        data = media.read_file(path)
    except FileNotFoundError:
        raise HTTPException(404) from None
    except media.MediaLocked:
        raise HTTPException(410, "This file is encrypted with a key this copy of FIT doesn't have.") from None
    ctype = mimetypes.guess_type(filename or path.name)[0] or "application/octet-stream"
    headers = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
    if filename:
        kind = "attachment" if attachment else "inline"
        ascii_name = filename.encode("ascii", "replace").decode().replace('"', "'")
        headers["Content-Disposition"] = f"{kind}; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename)}"
    return Response(data, media_type=ctype, headers=headers)


@media_router.get("/media/{rel:path}")
def media_file(rel: str):
    """Photos (originals, display copies, thumbnails) for the pages; replaces a plain file server."""
    root = media.settings.media_dir.resolve()
    path = (root / rel).resolve()
    if not path.is_relative_to(root) or path.parts[len(root.parts):][:1] not in (("photos",), ("documents",), ("accessories",)) \
            or not path.is_file():
        raise HTTPException(404)
    return _file_response(path)


def _firearm(db: Session, fid: int) -> Firearm:
    f = db.get(Firearm, fid)
    if not f:
        raise HTTPException(404)
    return f


def _photo(db: Session, fid: int, pid: int) -> Photo:
    p = db.get(Photo, pid)
    if not p or p.firearm_id != fid:
        raise HTTPException(404)
    return p


@router.post("/photos")
async def upload_photos(request: Request, fid: int, db: Session = Depends(get_db)):
    f = _firearm(db, fid)
    form = await request.form(max_files=20000, max_fields=20000)
    added = 0
    for up in form.getlist("photos"):
        if getattr(up, "filename", None):
            try:
                db.add(media.save_photo(f, up.filename, await up.read()))
                added += 1
            except media.PhotoError as e:
                flash(request, str(e), "warn")
    db.flush()
    db.refresh(f)
    # Fill any empty datasheet slots with the new photos.
    used = {p.datasheet_slot for p in f.photos if p.datasheet_slot}
    free = [n for n in (1, 2, 3) if n not in used]
    for p in f.photos:
        if not free:
            break
        if p.datasheet_slot is None:
            p.datasheet_slot = free.pop(0)
    db.commit()
    if added:
        flash(request, f"Uploaded {added} photo{'s' if added != 1 else ''}.")
    return redirect(f"/firearms/{fid}#photos")


@router.post("/photos/{pid}")
async def update_photo(request: Request, fid: int, pid: int, db: Session = Depends(get_db)):
    p = _photo(db, fid, pid)
    form = await request.form(max_files=20000, max_fields=20000)
    p.caption = s(form.get("caption"))
    slot = to_int(form.get("slot"))
    if slot not in (1, 2, 3):
        slot = None
    if slot != p.datasheet_slot:
        if slot:
            other = db.query(Photo).filter(Photo.firearm_id == fid, Photo.datasheet_slot == slot,
                                           Photo.id != p.id).first()
            if other:
                other.datasheet_slot = None
                db.flush()
        p.datasheet_slot = slot
    db.commit()
    return redirect(f"/firearms/{fid}#photos")


@router.post("/photos/{pid}/rotate")
async def rotate_photo(request: Request, fid: int, pid: int, db: Session = Depends(get_db)):
    p = _photo(db, fid, pid)
    form = await request.form()
    try:
        media.rotate_photo(p, clockwise=form.get("dir") != "left")
    except Exception as exc:  # noqa: BLE001
        flash(request, f"Could not turn the photo: {exc}", "error")
        return redirect(f"/firearms/{fid}#photo-{pid}")
    db.commit()
    if request.headers.get("x-requested-with") == "fetch":
        from fastapi.responses import JSONResponse
        return JSONResponse({"thumb": f"/media/{p.thumb_path}", "full": f"/media/{p.display_path}",
                             "original": f"/media/{p.path}"})
    return redirect(f"/firearms/{fid}#photo-{pid}")


@router.post("/datasheet-photos")
async def set_datasheet_photos(request: Request, fid: int, db: Session = Depends(get_db)):
    """Datasheet Photo 1, 2, 3 in one go (from dragging photos into the slots)."""
    form = await request.form()
    wanted = [to_int(form.get(f"slot{n}")) for n in (1, 2, 3)]
    photos = {p.id: p for p in db.query(Photo).filter(Photo.firearm_id == fid)}
    for p in photos.values():                    # clear first: slots must stay unique
        p.datasheet_slot = None
    db.flush()
    seen = set()
    for n, pid in enumerate(wanted, start=1):
        if pid in photos and pid not in seen:
            photos[pid].datasheet_slot = n
            seen.add(pid)
    db.commit()
    if request.headers.get("x-requested-with") == "fetch":
        from fastapi.responses import JSONResponse
        return JSONResponse({"ok": True})
    flash(request, "Datasheet photos saved.")
    return redirect(f"/firearms/{fid}#photos")


@router.post("/photos/{pid}/delete")
def delete_photo(request: Request, fid: int, pid: int, db: Session = Depends(get_db)):
    p = _photo(db, fid, pid)
    media.delete_photo_files(p)
    db.delete(p)
    db.commit()
    flash(request, "Photo deleted.")
    return redirect(f"/firearms/{fid}#photos")


@router.post("/documents")
async def upload_documents(request: Request, fid: int, db: Session = Depends(get_db)):
    f = _firearm(db, fid)
    form = await request.form(max_files=20000, max_fields=20000)
    kind = s(form.get("kind")) or "receipt"
    for up in form.getlist("files"):
        if getattr(up, "filename", None):
            db.add(media.save_document(f, up.filename, await up.read(), kind))
    db.commit()
    return redirect(f"/firearms/{fid}#documents")


@router.get("/documents/{did}")
def get_document(fid: int, did: int, db: Session = Depends(get_db)):
    d = db.get(Document, did)
    if not d or d.firearm_id != fid:
        raise HTTPException(404)
    return _file_response(media.abs_path(d.path), d.original_name, attachment=True)


@router.post("/documents/{did}/delete")
def delete_document(fid: int, did: int, db: Session = Depends(get_db)):
    d = db.get(Document, did)
    if d and d.firearm_id == fid:
        media.abs_path(d.path).unlink(missing_ok=True)
        db.delete(d)
        db.commit()
    return redirect(f"/firearms/{fid}#documents")

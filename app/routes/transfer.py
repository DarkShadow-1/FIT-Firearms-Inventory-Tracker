import secrets
import shutil
import tempfile
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy.orm import Session

from .. import __version__
from ..config import settings
from ..db import get_db
from ..services import transfer
from ..web import flash, redirect, render

router = APIRouter(prefix="/admin/transfer")

LABELS = [("firearms", "Firearms"), ("photos", "Photos"), ("documents", "Documents"),
          ("ammo", "Ammo entries"), ("accessories", "Accessories"), ("accessory_photos", "Accessory photos"),
          ("manufacturers", "Manufacturers"), ("sellers", "Sellers")]


@router.get("")
def page(request: Request, db: Session = Depends(get_db)):
    return render(request, "admin/transfer.html", {
        "counts": transfer.current_counts(db), "labels": LABELS,
        "filename": transfer.default_filename()})


@router.post("/export")
async def export(request: Request, background: BackgroundTasks, db: Session = Depends(get_db)):
    form = await request.form()
    pw, confirm = form.get("password") or "", form.get("confirm") or ""
    if pw != confirm:
        return JSONResponse({"error": "The passwords do not match."}, status_code=400)
    tmp = Path(tempfile.mkdtemp(dir=settings.data_dir))
    out = tmp / transfer.default_filename()
    try:
        meta = transfer.export_file(db, pw, out)
    except transfer.TransferError as e:
        shutil.rmtree(tmp, ignore_errors=True)
        return JSONResponse({"error": e.message}, status_code=400)
    from ..audit import log_event
    log_event(db, "transfer-export",
              f"Transfer file exported: {meta['counts'].get('firearms', 0)} firearms, "
              f"{meta['counts'].get('photos', 0)} photos")
    db.commit()
    background.add_task(shutil.rmtree, tmp, True)
    return FileResponse(out, media_type="application/octet-stream", headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(out.name)}",
        "Cache-Control": "no-store"})


@router.post("/import")
async def upload(request: Request):
    form = await request.form(max_files=5, max_fields=20)
    up = form.get("file")
    pw = form.get("password") or ""
    if not getattr(up, "filename", None):
        flash(request, "Choose a FIT transfer file (.fit).", "error")
        return redirect("/admin/transfer")
    token = secrets.token_hex(8)
    settings.import_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=settings.import_dir, delete=False) as f:
        shutil.copyfileobj(up.file, f, 1024 * 1024)
        src = Path(f.name)
    try:
        transfer.open_file(src, pw, token)
    except transfer.TransferError as e:
        flash(request, e.message, "error")
        return redirect("/admin/transfer")
    finally:
        src.unlink(missing_ok=True)
    return redirect(f"/admin/transfer/import/{token}")


@router.get("/import/{token}")
def preview(request: Request, token: str, db: Session = Depends(get_db)):
    try:
        meta = transfer.staged_meta(token)
    except transfer.TransferError as e:
        flash(request, e.message, "error")
        return redirect("/admin/transfer")
    return render(request, "admin/transfer_preview.html", {
        "token": token, "meta": meta, "counts": transfer.current_counts(db),
        "labels": LABELS, "this_version": __version__, "this_edition": settings.edition})


@router.post("/import/{token}")
async def confirm(request: Request, token: str, db: Session = Depends(get_db)):
    form = await request.form()
    if form.get("cancel"):
        transfer.discard(token)
        flash(request, "Import cancelled. Nothing was changed.")
        return redirect("/admin/transfer")
    if (form.get("confirm") or "").strip() != "REPLACE":
        flash(request, "Type REPLACE (in capitals) to confirm.", "error")
        return redirect(f"/admin/transfer/import/{token}")
    from ..auth import check_guard
    if not check_guard(request, db, form.get("guard_password") or ""):
        flash(request, "Wrong password – nothing was changed.", "error")
        return redirect(f"/admin/transfer/import/{token}")
    try:
        meta = transfer.apply(db, token, make_backup=form.get("skip_backup") != "on")
    except Exception as e:  # noqa: BLE001
        flash(request, f"Import failed – nothing was changed: {e}", "error")
        return redirect(f"/admin/transfer/import/{token}")
    c = meta.get("counts", {})
    flash(request, f"Import complete: this copy now matches the file from {meta.get('created', '')[:16].replace('T', ' ')} "
                   f"({c.get('firearms', 0)} firearms, {c.get('photos', 0)} photos).")
    return redirect("/")

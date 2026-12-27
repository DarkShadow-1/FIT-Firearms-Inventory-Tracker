from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Firearm
from ..services import importer
from ..web import flash, redirect, render

router = APIRouter(prefix="/import")

EXAMPLE = Path(__file__).resolve().parents[1] / "assets" / "FIT Example Spreadsheet.xlsx"


@router.get("/example.xlsx")
def example_spreadsheet():
    return FileResponse(EXAMPLE, media_type=(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        headers={"Content-Disposition":
                 f"attachment; filename*=UTF-8''{quote(EXAMPLE.name)}"})


@router.get("")
def import_form(request: Request, db: Session = Depends(get_db)):
    return render(request, "import/upload.html", {"existing": db.query(Firearm).count()})


@router.post("")
async def upload(request: Request):
    form = await request.form(max_files=20000, max_fields=20000)
    wb = form.get("workbook")
    if not getattr(wb, "filename", None):
        flash(request, "Choose the spreadsheet (.xlsx or .xlsm) to import.", "error")
        return redirect("/import")
    try:
        token = importer.stage(wb.filename, await wb.read())
    except importer.ImportError_ as e:
        flash(request, str(e), "error")
        return redirect("/import")
    return redirect(f"/import/{token}")


@router.get("/{token}")
def preview(request: Request, token: str, db: Session = Depends(get_db)):
    try:
        ctx = importer.preview(db, token)
    except importer.ImportError_ as e:
        flash(request, str(e), "error")
        return redirect("/import")
    return render(request, "import/preview.html", ctx)


@router.post("/{token}")
async def commit(request: Request, token: str, db: Session = Depends(get_db)):
    form = await request.form(max_files=20000, max_fields=20000)
    if form.get("cancel"):
        importer.discard(token)
        flash(request, "Import cancelled.")
        return redirect("/import")
    try:
        result = importer.commit(db, token, form)
    except importer.ImportError_ as e:
        db.rollback()
        flash(request, str(e), "error")
        return redirect(f"/import/{token}")
    return render(request, "import/done.html", result)

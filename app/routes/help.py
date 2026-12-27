from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse

from ..web import render

router = APIRouter()

GUIDE = Path(__file__).resolve().parents[1] / "assets" / "FIT Instructions Guide.pdf"


@router.get("/help/guide.pdf")
def guide_pdf(dl: str = ""):
    """The FIT Instructions Guide (the complete manual, 4.0) – the button at the top of Help."""
    disp = "attachment" if dl else "inline"
    return FileResponse(GUIDE, media_type="application/pdf",
                        headers={"Content-Disposition": f"{disp}; filename*=UTF-8''{quote(GUIDE.name)}"})


@router.get("/help")
def help_page(request: Request):
    return render(request, "help.html", {})

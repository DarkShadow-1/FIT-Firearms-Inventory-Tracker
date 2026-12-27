"""Desktop apps in browser mode: Quit on the menu bar (FIT 2.6). See app/desktop_gate.py."""
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from .. import desktop_gate

router = APIRouter()


@router.post("/desktop/quit")
def desktop_quit(request: Request):
    if not desktop_gate.enabled():
        return HTMLResponse("Not available.", status_code=404)
    desktop_gate.quit_now()
    from ..web import render
    return render(request, "desktop_closed.html", {})


@router.get("/desktop/new-link")
def desktop_new_link(request: Request):
    """Another start of the app while FIT runs: a new one-time link for a new browser tab.
    Only for the launcher (its secret header, from this computer)."""
    from fastapi.responses import PlainTextResponse
    if not desktop_gate.enabled() or not desktop_gate._desktop_header(request.scope):
        return PlainTextResponse("Not available.", status_code=404)
    return PlainTextResponse(desktop_gate.new_link())

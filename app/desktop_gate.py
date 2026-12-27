"""Desktop apps in browser mode (the Linux app, and `FIT --browser` on Windows/Mac), FIT 2.6.

In browser mode FIT runs on this computer at http://127.0.0.1:<port>, where any program or other
user of the computer could reach it. So only the browser that FIT itself opened may use it:

- the launcher opens a one-time link, /desktop/open?t=<token> (works once, for 2 minutes)
- that sets the `fit_desktop` cookie: an HMAC of a value that changes every time FIT starts,
  so the cookie is useless after FIT quits
- every other request without that cookie gets "Open FIT from its menu entry" (403)
- /desktop/quit (Quit on the menu bar) stops FIT

The launcher's own requests (secret X-FIT-Desktop header) pass, as in window mode.
"""
import hashlib
import hmac
import html
import secrets
import threading
import time

from .config import settings

COOKIE = "fit_desktop"
LINK_SECONDS = 120
_start_nonce = secrets.token_hex(16)
_links: dict[str, float] = {}
_lock = threading.Lock()
_on_quit = None          # set by the launcher


def enabled() -> bool:
    return settings.is_desktop and settings.desktop_browser


def new_link() -> str:
    """A one-time path that lets the browser in (used by the launcher)."""
    tok = secrets.token_urlsafe(24)
    now = time.time()
    with _lock:
        for k, exp in list(_links.items()):
            if exp < now:
                _links.pop(k, None)
        _links[tok] = now + LINK_SECONDS
    return f"/desktop/open?t={tok}"


def _use(tok: str) -> bool:
    with _lock:
        exp = _links.pop(tok or "", None)
    return bool(exp and exp >= time.time())


def _cookie_value() -> str:
    return hmac.new(settings.session_secret.encode(), b"fit-desktop-browser:" + _start_nonce.encode(),
                    hashlib.sha256).hexdigest()


def set_quit_handler(fn) -> None:
    global _on_quit
    _on_quit = fn


def quit_now() -> bool:
    if _on_quit is None:
        return False
    threading.Timer(0.5, _on_quit).start()        # let the "FIT has closed" page go out first
    return True


def _page(title: str, body: str, status: int) -> tuple[int, bytes]:
    doc = (f"<!doctype html><html lang=en><head><meta charset=utf-8><title>{html.escape(title)}</title>"
           "<meta name=viewport content='width=device-width, initial-scale=1'>"
           "<link rel=stylesheet href=/static/fit.css></head><body>"
           f"<div class='auth panel'><h1>{html.escape(title)}</h1>{body}</div>"
           "</body></html>")
    return status, doc.encode()


def _desktop_header(scope) -> bool:
    tok = settings.desktop_token
    client = scope.get("client") or ("", 0)
    if not tok or client[0] not in ("127.0.0.1", "::1"):
        return False
    for k, v in scope.get("headers", []):
        if k == b"x-fit-desktop":
            return hmac.compare_digest(v.decode("latin-1"), tok)
    return False


def _cookie(scope) -> str:
    for k, v in scope.get("headers", []):
        if k == b"cookie":
            for part in v.decode("latin-1").split(";"):
                name, _, val = part.strip().partition("=")
                if name == COOKIE:
                    return val
    return ""


class DesktopGateMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not enabled():
            return await self.app(scope, receive, send)
        path = scope.get("path", "")
        if path == "/healthz" or path.startswith("/static/") or _desktop_header(scope):
            return await self.app(scope, receive, send)
        if path == "/desktop/open":
            from urllib.parse import parse_qs
            tok = (parse_qs(scope.get("query_string", b"").decode()).get("t") or [""])[0]
            if _use(tok):
                cookie = (f"{COOKIE}={_cookie_value()}; Path=/; HttpOnly; SameSite=Strict").encode()
                await send({"type": "http.response.start", "status": 303,
                            "headers": [(b"location", b"/"), (b"set-cookie", cookie),
                                        (b"cache-control", b"no-store")]})
                return await send({"type": "http.response.body", "body": b""})
            status, body = _page("Link already used",
                                 "<p>This link works once. Open FIT again from its menu entry (or run the "
                                 "app again) – it opens a new browser tab.</p>", 403)
            return await self._send(send, status, body)
        if hmac.compare_digest(_cookie(scope), _cookie_value()):
            return await self.app(scope, receive, send)
        status, body = _page("Open FIT from its menu entry",
                             "<p>For your security, FIT only answers the browser tab it opened itself.</p>"
                             "<p>Start FIT from your applications menu (or run the app again): if it's "
                             "already running, it opens a new tab here.</p>", 403)
        return await self._send(send, status, body)

    @staticmethod
    async def _send(send, status, body):
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", b"text/html; charset=utf-8"),
                                (b"cache-control", b"no-store")]})
        await send({"type": "http.response.body", "body": body})

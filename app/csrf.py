"""CSRF tokens (FIT 2.4): every form post and every background request must carry this session's
token, so another website can't make your browser submit FIT's forms.

- The token is random, kept in the (signed) session, and also in a readable cookie "fit_csrf"
  for the page's JavaScript.
- Forms: security.headers_middleware adds <input type="hidden" name="csrf_token"> as the FIRST
  field of every method="post" form on every page FIT sends – no form can be missed.
- Background requests (fit.js): the X-CSRF-Token header.
- Checking reads only what it needs: the header, the (small) urlencoded body, or just the first
  part of a multipart upload – a 4 GB Transfer file isn't held in memory to find the token.
- A post whose session has expired goes to the sign-in page; a wrong token gets a short error.
"""
import hmac
import logging
import secrets
from urllib.parse import parse_qs

from starlette.responses import HTMLResponse, RedirectResponse

from .config import settings

log = logging.getLogger("fit")

FIELD, HEADER, COOKIE = "csrf_token", "x-csrf-token", "fit_csrf"
SAFE = {"GET", "HEAD", "OPTIONS"}
EXEMPT = ("/healthz",)
MAX_FORM = 2 * 1024 * 1024          # urlencoded forms are small
MAX_FIRST_PART = 256 * 1024         # the token is the first part of a multipart upload


def token(session: dict) -> str:
    t = session.get("csrf")
    if not t:
        t = session["csrf"] = secrets.token_urlsafe(32)
    return t


def _same(a, b) -> bool:
    return bool(a) and bool(b) and hmac.compare_digest(str(a), str(b))


FAILED = """<!doctype html><meta charset="utf-8"><title>FIT</title>
<body style="font-family:system-ui;max-width:34rem;margin:4rem auto;padding:0 1rem">
<h1>This page has expired</h1><p>The form you sent belongs to an old copy of this page, so FIT
didn't accept it (this protects you from other websites sending forms to FIT).</p>
<p>Go back, reload the page, and try again.</p><p><a href="/">Open FIT</a></p></body>"""


class CSRFMiddleware:
    """Pure ASGI, inside SessionMiddleware (it needs scope["session"])."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        session = scope.get("session")
        if session is None:
            return await self.app(scope, receive, send)
        expected = token(session)

        async def send_with_cookie(message):
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                current = token(session)     # signing in/out starts a new session (and token)
                cookie = (f"{COOKIE}={current}; Path=/; SameSite=Strict"
                          + ("; Secure" if settings.secure_cookies else ""))
                headers.append((b"set-cookie", cookie.encode()))
                message = {**message, "headers": headers}
            await send(message)

        method, path = scope["method"], scope["path"]
        if method in SAFE or path.startswith(EXEMPT) or self._desktop(scope):
            return await self.app(scope, receive, send_with_cookie)

        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        if _same(headers.get(HEADER), expected):
            return await self.app(scope, receive, send_with_cookie)

        ctype = headers.get("content-type", "")
        buffered, more = [], True
        got = None
        try:
            if ctype.startswith("application/x-www-form-urlencoded"):
                body = b""
                while more and len(body) <= MAX_FORM:
                    m = await receive()
                    buffered.append(m)
                    body += m.get("body", b"")
                    more = m.get("more_body", False)
                got = (parse_qs(body.decode("latin-1")).get(FIELD) or [None])[0]
            elif ctype.startswith("multipart/form-data") and "boundary=" in ctype:
                boundary = ctype.split("boundary=", 1)[1].split(";")[0].strip().strip('"').encode()
                data = b""
                while more and len(data) <= MAX_FIRST_PART:
                    m = await receive()
                    buffered.append(m)
                    data += m.get("body", b"")
                    more = m.get("more_body", False)
                    got = _first_part(data, boundary)
                    if got is not False:
                        break
                if got is False:
                    got = None
        except Exception:  # noqa: BLE001
            got = None

        if not _same(got, expected):
            return await self._reject(scope, receive, send, session)

        # replay what was read, then carry on streaming the rest of the body
        async def replay():
            if buffered:
                return buffered.pop(0)
            return await receive()
        return await self.app(scope, replay, send_with_cookie)

    @staticmethod
    def _desktop(scope) -> bool:
        """The desktop launcher's own requests (secret header, from this computer)."""
        tok = settings.desktop_token
        if not tok:
            return False
        client = scope.get("client") or ("", 0)
        for k, v in scope.get("headers", []):
            if k == b"x-fit-desktop":
                return client[0] in ("127.0.0.1", "::1") and hmac.compare_digest(v.decode(), tok)
        return False

    async def _reject(self, scope, receive, send, session):
        path = scope["path"]
        if not session.get("user"):
            # usually a page left open until its session expired: start again with a fresh page
            log.info("CSRF: no valid token for %s (not signed in / session expired)", path)
            resp = RedirectResponse("/setup" if path.startswith("/setup") else "/login?expired=3",
                                    status_code=303)
        else:
            log.warning("CSRF: form token missing or wrong for %s %s", scope["method"], path)
            from .audit import log_event
            from .db import SessionLocal
            try:
                with SessionLocal() as db:
                    log_event(db, "csrf", f"Rejected a form without a valid token: {scope['method']} {path}")
                    db.commit()
            except Exception:  # noqa: BLE001
                pass
            resp = HTMLResponse(FAILED, status_code=403)
        await resp(scope, receive, send)


def _first_part(data: bytes, boundary: bytes):
    """The value of the first multipart part if it's the token field; None if the first part is
    something else; False if more data is needed."""
    start = data.find(b"--" + boundary)
    if start < 0:
        return False
    head_end = data.find(b"\r\n\r\n", start)
    if head_end < 0:
        return False
    head = data[start:head_end].decode("latin-1", "replace")
    if f'name="{FIELD}"' not in head:
        return None
    end = data.find(b"\r\n--" + boundary, head_end + 4)
    if end < 0:
        return False
    return data[head_end + 4:end].decode("latin-1")

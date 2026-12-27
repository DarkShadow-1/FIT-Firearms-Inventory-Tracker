"""Security headers on every response (FIT 2.2).

Content-Security-Policy: pages may only load scripts, styles, images and fonts from FIT itself;
inline <script> blocks need this page's nonce (templates: nonce="{{ CSP_NONCE }}"); nothing may
frame FIT; forms may only post to FIT. The desktop apps also allow 'unsafe-eval', which the
pywebview bridge (the Windows/Mac window) needs for its calls into the app.
"""
import re
import secrets

from fastapi import Request
from starlette.responses import Response

from .config import settings


def _csp(nonce: str) -> str:
    script = f"'self' 'nonce-{nonce}'" + (" 'unsafe-eval'" if settings.is_desktop else "")
    return "; ".join([
        "default-src 'self'",
        f"script-src {script}",
        "style-src 'self' 'unsafe-inline'",      # style="" attributes in the templates
        "img-src 'self' data: blob:",
        "font-src 'self'",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors 'self'",
    ])


MEDIA_CSP = "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; sandbox"

PERMISSIONS = "camera=(self), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()"


async def headers_middleware(request: Request, call_next):
    nonce = secrets.token_urlsafe(16)
    request.state.csp_nonce = nonce
    response = await call_next(request)
    if "text/html" in response.headers.get("content-type", "") and "session" in request.scope:
        response = await _add_form_tokens(response, request)
    h = response.headers
    path = request.url.path
    if path.startswith("/media/") or "/documents/" in path:
        # a stored file, opened on its own: never runs anything
        h.setdefault("Content-Security-Policy", MEDIA_CSP)
    else:
        h.setdefault("Content-Security-Policy", _csp(nonce))
    h.setdefault("X-Content-Type-Options", "nosniff")
    h.setdefault("X-Frame-Options", "SAMEORIGIN")
    h.setdefault("Referrer-Policy", "same-origin")
    h.setdefault("Permissions-Policy", PERMISSIONS)
    h.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    h.setdefault("Cross-Origin-Resource-Policy", "same-origin")
    if request.url.scheme == "https":
        # Only sent over HTTPS (Docker, through Caddy). Browsers ignore it for IP addresses.
        h.setdefault("Strict-Transport-Security", "max-age=31536000")
    return response


_FORM_POST = re.compile(rb"<form\b[^>]*\bmethod\s*=\s*[\"']?post\b[^>]*>", re.I)


async def _add_form_tokens(response, request):
    """Put this session's CSRF token as the first field of every method="post" form on the page."""
    from .csrf import FIELD, token
    body = b""
    async for chunk in response.body_iterator:
        body += chunk if isinstance(chunk, bytes) else chunk.encode()
    tok = token(request.scope["session"]).encode()
    field = b'<input type="hidden" name="' + FIELD.encode() + b'" value="' + tok + b'">'
    body = _FORM_POST.sub(lambda m: m.group(0) + field, body)
    out = Response(body, status_code=response.status_code, background=response.background)
    # keep every header as it was (several Set-Cookie lines), except the length, which changed
    out.raw_headers = [(k, v) for k, v in response.raw_headers if k.lower() != b"content-length"] + \
                      [(b"content-length", str(len(body)).encode())]
    return out

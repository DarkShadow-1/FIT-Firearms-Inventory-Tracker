"""Shared web helpers: templates, flash messages, form parsing."""
import re
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlparse
from typing import Optional

from fastapi import Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from . import APP_NAME, APP_SHORT, __version__

TEMPLATE_DIR = Path(__file__).parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATE_DIR))


def money(v) -> str:
    if v is None or v == "":
        return ""
    try:
        return "${:,.2f}".format(Decimal(v))
    except (InvalidOperation, ValueError):
        return str(v)


def fmt_date(v, fmt: str = "") -> str:
    if not v:
        return ""
    if isinstance(v, datetime):
        # FIT stores times in UTC. PostgreSQL returns them with their time zone; SQLite (the
        # Windows/Mac apps) returns them without one – they're still UTC, so convert both.
        if v.tzinfo is None:
            v = v.replace(tzinfo=timezone.utc)
        v = v.astimezone()
        return v.strftime(fmt or "%m/%d/%Y %I:%M %p")
    if isinstance(v, date):
        return v.strftime("%m/%d/%Y")
    return str(v)


def yesno(v) -> str:
    return "Yes" if v is True else "No" if v is False else ""


templates.env.filters["money"] = money
templates.env.filters["yesno"] = yesno
templates.env.filters["date"] = fmt_date
from .config import settings as _settings  # noqa: E402
from .platform_text import words as _platform_words  # noqa: E402

templates.env.globals.update(APP_NAME=APP_NAME, APP_SHORT=APP_SHORT, VERSION=__version__,
                             DESKTOP=_settings.is_desktop, EDITION=_settings.edition,
                             BROWSER_MODE=_settings.desktop_browser,
                             KEY_STORE_FILE=_settings.key_store == "file",
                             **_platform_words(_settings.edition))


def get_theme() -> str:
    """Light or dark – kept in the database so it survives restarts (and the desktop apps)."""
    try:
        from .db import SessionLocal
        from .models import AppMeta
        with SessionLocal() as db:
            m = db.get(AppMeta, "ui_theme")
            return "dark" if m and m.value == "dark" else "light"
    except Exception:  # noqa: BLE001 – before the database exists
        return "light"


def set_theme(theme: str) -> str:
    from .db import SessionLocal
    from .models import AppMeta
    theme = "dark" if theme == "dark" else "light"
    with SessionLocal() as db:
        m = db.get(AppMeta, "ui_theme")
        if m:
            m.value = theme
        else:
            db.add(AppMeta(key="ui_theme", value=theme))
        db.commit()
    return theme


def render(request: Request, name: str, ctx: Optional[dict] = None, status_code: int = 200):
    ctx = dict(ctx or {})
    ctx.setdefault("theme", get_theme())
    ctx["request"] = request
    ctx["CSP_NONCE"] = getattr(request.state, "csp_nonce", "")
    ctx["flashes"] = request.session.pop("flash", []) if "session" in request.scope else []
    ctx["user"] = request.session.get("user") if "session" in request.scope else None
    prefs = getattr(request.state, "prefs", None)
    if prefs is None:
        from . import prefs as _prefs
        prefs = _prefs.load()
    ctx["prefs"] = prefs
    ctx["login_off"] = prefs.login_off and prefs.setup_done
    from .config import settings as _s
    signed_in = bool(ctx["user"])
    # Docker with sign-in off: Reset / Replace / turning sign-in on still need the password
    ctx["guard"] = ctx["login_off"] and not signed_in and not _s.is_desktop
    if ctx["login_off"] and not ctx["user"]:
        ctx["user"] = "(no sign-in)"
    from .services.keycheck import STATUS
    ctx["key_problem"] = None if STATUS["ok"] else STATUS["message"]
    ctx["BROWSER_MODE"] = _s.desktop_browser          # can change at run time (no app window)
    return templates.TemplateResponse(request, name, ctx, status_code=status_code)


def flash(request: Request, message: str, kind: str = "ok") -> None:
    request.session.setdefault("flash", []).append({"kind": kind, "msg": message})


def safe_path(url: str, default: str = "/") -> str:
    """Only a path on FIT itself ("/firearms?x#y"): never another site, including the "//host" and "/\\host"
    forms browsers treat as another site. Used for every redirect, so a "back" value from a form can't
    send the browser elsewhere (CodeQL: URL redirection)."""
    url = (url or "").strip().replace("\\", "/")      # browsers read "\\" as "/"
    if any(c in url for c in "\r\n\t"):
        return default
    # urlparse: "//host…" has a netloc, "https:…" a scheme – both would be another site
    if not urlparse(url).netloc and not urlparse(url).scheme and url.startswith("/"):
        return url
    return default


def redirect(url: str) -> RedirectResponse:
    return RedirectResponse(safe_path(url), status_code=303)


# ---- form parsing ----------------------------------------------------------
def s(v) -> Optional[str]:
    v = (v or "").strip() if isinstance(v, str) else v
    return v or None


def to_int(v) -> Optional[int]:
    v = s(v)
    if v is None:
        return None
    try:
        return int(v)
    except ValueError:
        return None


def to_money(v) -> Optional[Decimal]:
    v = s(v)
    if v is None:
        return None
    v = re.sub(r"[,$\s]", "", str(v))
    try:
        return Decimal(v).quantize(Decimal("0.01"))
    except InvalidOperation:
        raise ValueError(f"'{v}' is not a valid amount")


def to_date(v) -> Optional[date]:
    v = s(v)
    if v is None:
        return None
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y"):
        try:
            return datetime.strptime(v, fmt).date()
        except ValueError:
            pass
    raise ValueError(f"'{v}' is not a valid date")


def safe_filename(name: str) -> str:
    """Same idea as the workbook's CleanFileName: strip characters Windows rejects."""
    name = re.sub(r'[\\/:*?"<>|]+', "", name)
    name = " ".join(name.split()).strip(" .")
    return name or "Firearm"


def confirm_duplicates(request, form, pairs, action: str):
    """Page that lists duplicate serials and re-posts the same form with "Save anyway"."""
    fields, had_files = [], False
    for k, v in form.multi_items():
        if hasattr(v, "filename"):
            had_files = had_files or bool(v.filename)
            continue
        if k != "confirm_duplicates":
            fields.append((k, v))
    return render(request, "serial_confirm.html",
                  {"pairs": pairs, "fields": fields, "action": action, "had_files": had_files},
                  status_code=409)

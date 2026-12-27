"""Is a newer FIT available? (FIT 4.0)

FIT asks GitHub for its latest release – one small request, at most once a day, while FIT is
running. It sends nothing about the inventory: only the request itself (and FIT's version in
the User-Agent). Admin → About → Updates turns it off.

The result is kept in app_meta ("update_check") so it survives a restart. Admin shows the new
version's changelog; the desktop and Android apps also offer the download for that device.
"""
import html
import json
import logging
import os
import platform
import re
import threading
import time
import urllib.request
from datetime import datetime, timedelta

from .. import __version__
from ..config import settings

log = logging.getLogger("fit.updates")

REPO = "DarkShadow-1/FIT-Firearms-Inventory-Tracker"
RELEASES_PAGE = f"https://github.com/{REPO}/releases"
# FIT_UPDATE_URL: the tests point this at a local file or server (file:// or http://)
API_URL = os.environ.get("FIT_UPDATE_URL", f"https://api.github.com/repos/{REPO}/releases/latest")
EVERY = timedelta(hours=24)
META_KEY = "update_check"
PREF_KEY = "update_check_off"


def version_tuple(v: str) -> tuple:
    m = re.match(r"^v?(\d+)\.(\d+)\.(\d+)", (v or "").strip())
    return tuple(int(x) for x in m.groups()) if m else (0, 0, 0)


def newer(latest: str, current: str = __version__) -> bool:
    return version_tuple(latest) > version_tuple(current)


# ---- which download fits this copy of FIT ---------------------------------------------------
def asset_pattern(edition: str = None, machine: str = None) -> str:
    """The release file for this edition and processor ('' for Docker: it updates differently)."""
    edition = edition or settings.edition
    machine = (machine or platform.machine() or "").lower()
    arm = machine in ("arm64", "aarch64", "armv8", "armv8l") or machine.startswith("arm")
    if edition == "windows":
        return r"^FIT-Setup-[\d.]+-arm64\.exe$" if arm else r"^FIT-Setup-[\d.]+\.exe$"
    if edition == "mac":
        return r"^FIT-[\d.]+-mac-arm64\.dmg$" if arm else r"^FIT-[\d.]+-mac-intel\.dmg$"
    if edition == "linux":
        return r"^FIT-[\d.]+-linux-arm64\.AppImage$" if arm else r"^FIT-[\d.]+-linux-x64\.AppImage$"
    if edition == "android":
        return r"^FIT-[\d.]+-android\.apk$"
    return ""


def pick_asset(assets: list, edition: str = None, machine: str = None) -> dict:
    pat = asset_pattern(edition, machine)
    if not pat:
        return {}
    for a in assets or []:
        if re.match(pat, a.get("name", "")):
            return a
    return {}


# ---- the check ------------------------------------------------------------------------------
def _ssl_context():
    import ssl
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:  # noqa: BLE001
        return ssl.create_default_context()


def fetch_latest(timeout: float = 10) -> dict:
    """Ask GitHub for the latest release. Raises on network/format errors."""
    req = urllib.request.Request(API_URL, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": f"FIT/{__version__} ({settings.edition})",
    })
    kw = {"context": _ssl_context()} if API_URL.startswith("https:") else {}
    with urllib.request.urlopen(req, timeout=timeout, **kw) as r:   # noqa: S310 (fixed URL)
        data = json.loads(r.read().decode("utf-8"))
    tag = data.get("tag_name") or data.get("name") or ""
    if version_tuple(tag) == (0, 0, 0):
        raise ValueError(f"no version in the release ({tag!r})")
    return {
        "latest": ".".join(str(x) for x in version_tuple(tag)),
        "url": data.get("html_url") or RELEASES_PAGE,
        "notes": (data.get("body") or "")[:60000],
        "published": (data.get("published_at") or "")[:10],
        "assets": [{"name": a.get("name", ""), "url": a.get("browser_download_url", ""),
                    "size": a.get("size", 0), "digest": a.get("digest") or ""} for a in data.get("assets") or []],
    }


def _meta_get(db, key):
    from ..models import AppMeta
    m = db.get(AppMeta, key)
    return m.value if m else None


def _meta_set(db, key, value):
    from ..models import AppMeta
    m = db.get(AppMeta, key)
    if m:
        m.value = value
    else:
        db.add(AppMeta(key=key, value=value))


def enabled(db) -> bool:
    if os.environ.get("FIT_UPDATE_CHECK", "1").strip().lower() in ("0", "false", "no", "off"):
        return False
    return _meta_get(db, PREF_KEY) != "1"


def set_enabled(db, on: bool) -> None:
    _meta_set(db, PREF_KEY, "0" if on else "1")


def stored(db) -> dict:
    try:
        return json.loads(_meta_get(db, META_KEY) or "{}")
    except ValueError:
        return {}


def check_now(db) -> dict:
    """Check GitHub now and remember the result (also the error, so Admin can show it)."""
    info = stored(db)
    info["checked"] = datetime.now().isoformat(timespec="seconds")
    try:
        info.update(fetch_latest())
        info["error"] = ""
    except Exception as exc:  # noqa: BLE001 – offline, GitHub down, rate limit…
        info["error"] = str(exc)[:300] or exc.__class__.__name__
        log.info("Update check failed: %s", info["error"])
    _meta_set(db, META_KEY, json.dumps(info))
    db.commit()
    return info


def status(db) -> dict:
    """What Admin and the dashboard show. Never contacts GitHub (see check_now / the thread)."""
    info = stored(db)
    on = enabled(db)
    latest = info.get("latest", "")
    asset = pick_asset(info.get("assets", [])) if settings.is_desktop else {}
    return {
        "enabled": on,
        "current": __version__,
        "latest": latest,
        "available": on and bool(latest) and newer(latest),
        "url": info.get("url") or RELEASES_PAGE,
        "notes_html": notes_html(info.get("notes", "")),
        "published": info.get("published", ""),
        "checked": (info.get("checked") or "").replace("T", " ")[:16],
        "error": info.get("error", ""),
        "download": asset.get("url", ""),
        "download_name": asset.get("name", ""),
        "download_size": asset.get("size", 0),
        "can_install": bool(asset) and __import__("app.services.updater", fromlist=["x"]).can_install(asset),
        "releases_page": RELEASES_PAGE,
    }


def _due(db) -> bool:
    try:
        last = datetime.fromisoformat(stored(db).get("checked", ""))
    except ValueError:
        return True
    return datetime.now() - last >= EVERY


def _loop() -> None:
    from ..db import SessionLocal
    time.sleep(float(os.environ.get("FIT_UPDATE_DELAY", "20")))   # let FIT finish starting first
    while True:
        try:
            with SessionLocal() as db:
                if enabled(db) and _due(db):
                    check_now(db)
        except Exception:  # noqa: BLE001
            log.exception("Update check failed")
        time.sleep(3600)


def start_checker() -> None:
    threading.Thread(target=_loop, name="fit-updates", daemon=True).start()


# ---- the changelog, shown on Admin ------------------------------------------------------------
_INLINE = [
    (re.compile(r"`([^`]+)`"), r"<code>\1</code>"),
    (re.compile(r"\*\*([^*]+)\*\*"), r"<strong>\1</strong>"),
    (re.compile(r"(?<![\w*])\*([^*\n]+)\*(?!\w)"), r"<em>\1</em>"),
    (re.compile(r"\[([^\]]+)\]\((https://[^)\s]+)\)"), r'<a href="\2" target="_blank" rel="noopener">\1</a>'),
]


def _inline(t: str) -> str:
    t = html.escape(t, quote=False)
    for rx, rep in _INLINE:
        t = rx.sub(rep, t)
    return t


def notes_html(md: str) -> str:
    """The release notes (Markdown from GitHub) as simple, safe HTML: headings, lists, tables as text,
    paragraphs. Everything is escaped first; only the tags made here are added."""
    out, in_list, para = [], False, []

    def end_para():
        if para:
            out.append("<p>" + _inline(" ".join(para)) + "</p>")
            para.clear()

    for raw in (md or "").replace("\r\n", "\n").split("\n"):
        line = raw.rstrip()
        m_h = re.match(r"^(#{1,6})\s+(.*)$", line)
        m_li = re.match(r"^\s*[-*+]\s+(.*)$", line)
        if m_h:
            end_para()
            if in_list:
                out.append("</ul>"); in_list = False
            level = min(len(m_h.group(1)) + 2, 6)
            out.append(f"<h{level}>{_inline(m_h.group(2))}</h{level}>")
        elif m_li:
            end_para()
            if not in_list:
                out.append("<ul>"); in_list = True
            out.append("<li>" + _inline(m_li.group(1)) + "</li>")
        elif line.strip() == "":
            end_para()
            if in_list:
                out.append("</ul>"); in_list = False
        elif re.match(r"^\s*\|?\s*:?-{3,}", line):
            continue                                  # a table's |---|---| line
        elif line.lstrip().startswith("|"):
            end_para()
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            out.append("<p class=\"small\">" + " · ".join(_inline(c) for c in cells if c) + "</p>")
        elif in_list and raw.startswith("  "):
            out[-1] = out[-1][:-5] + " " + _inline(line.strip()) + "</li>"
        else:
            para.append(line.strip())
    end_para()
    if in_list:
        out.append("</ul>")
    return "\n".join(out)

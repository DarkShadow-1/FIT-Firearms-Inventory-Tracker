"""PDF rendering, using templates that copy the workbook layouts.

Two engines produce the same pages:
  * WeasyPrint – the Docker image (needs Pango, which is easy on Linux).
  * Chromium   – the desktop apps: Microsoft Edge (built into Windows) or Google Chrome
                 printing to PDF in headless mode, so no extra libraries need bundling.
"""
import contextvars
import io
import os
import shutil
import logging
from typing import Optional
import subprocess
import sys
import tempfile
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from PIL import Image

from .. import APP_NAME
from ..config import settings
from ..models import Firearm
from ..web import safe_filename, templates


# Datasheet photo box (points): three across a 7.5in-wide page, 2.15in tall.
PHOTO_BOX_W = 170.0
PHOTO_BOX_H = 154.0


log = logging.getLogger("fit.pdf")


class PdfError(RuntimeError):
    pass


def _html(template: str, for_browser: bool, http_media: bool = None, **ctx) -> str:
    """for_browser: add the CSS a browser needs; http_media: photos as /media/ URLs."""
    if http_media is None:
        http_media = for_browser
    ctx.setdefault("APP_NAME", APP_NAME)
    ctx.setdefault("printed", datetime.now().strftime("%m/%d/%Y %I:%M %p"))
    ctx["for_browser"] = for_browser
    ctx["photo_box"] = lambda p: photo_box(p, http_media)
    ctx["box_w"], ctx["box_h"] = PHOTO_BOX_W, PHOTO_BOX_H
    return templates.get_template(template).render(**ctx)


# Photos are encrypted on disk, so the PDF engine gets decrypted copies in a private temporary
# folder that only exists while one PDF is being made.
_photo_dir: contextvars.ContextVar = contextvars.ContextVar("fit_pdf_photos", default=None)


def _render(template: str, **ctx) -> bytes:
    with tempfile.TemporaryDirectory(prefix="fit-pdfphotos-") as tmp:
        try:
            os.chmod(tmp, 0o700)
        except OSError:
            pass
        token = _photo_dir.set(Path(tmp))
        try:
            if settings.pdf_engine == "chromium":
                return _chromium_pdf(_html(template, True, http_media=False, **ctx))
            from weasyprint import HTML  # imported here so the desktop apps don't need it
            html = _html(template, False, **ctx)
            return HTML(string=html, base_url=tmp).write_pdf()
        finally:
            _photo_dir.reset(token)


# ---- Chromium (Edge / Chrome) engine ----------------------------------------------
def browser_candidates() -> list[str]:
    """PDF engines to try, best first: the one shipped with FIT, then Edge, then Chrome."""
    out = []
    if settings.browser_path and Path(settings.browser_path).exists():
        out.append(settings.browser_path)
    paths = []
    if sys.platform == "win32":
        bases = [os.environ.get(v) for v in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
        paths += [Path(b) / "Microsoft/Edge/Application/msedge.exe" for b in bases if b]
        paths += [Path(b) / "Google/Chrome/Application/chrome.exe" for b in bases if b]
    elif sys.platform == "darwin":
        for app in ("Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                    "Google Chrome.app/Contents/MacOS/Google Chrome",
                    "Chromium.app/Contents/MacOS/Chromium"):
            paths += [Path("/Applications") / app, Path.home() / "Applications" / app]
    out += [str(p) for p in paths if p.exists()]
    for name in ("msedge", "microsoft-edge", "google-chrome", "chromium", "chromium-browser", "chrome"):
        found = shutil.which(name)
        if found:
            out.append(found)
    seen, unique = set(), []
    for c in out:
        key = os.path.normcase(os.path.abspath(c))
        if key not in seen:
            seen.add(key)
            unique.append(c)
    return unique


def find_browser() -> str:
    if EXTERNAL_ENGINE:
        return EXTERNAL_ENGINE_NAME
    c = browser_candidates()
    if not c:
        raise PdfError("Making PDFs needs Microsoft Edge, Google Chrome or Chromium, and none was found.")
    return c[0]


_working_engine: Optional[str] = None   # remembered after the first success

# The Android app sets this: a function (html_path, pdf_path) that prints the page to a PDF with
# Android's own web engine (the same Chromium engine), since there is no browser program to run.
EXTERNAL_ENGINE = None
EXTERNAL_ENGINE_NAME = "Android WebView"


def _run_engine(exe: str, html_path: Path, out: Path, profile: Path):
    # The headless shell shipped with FIT is always headless.
    name = Path(exe).name
    shell = "headless-shell" in name or "headless_shell" in name
    mode = [] if shell else ["--headless=new"]
    args = [exe, *mode, "--disable-gpu", "--no-first-run",
            "--no-default-browser-check", "--disable-extensions", "--mute-audio",
            f"--user-data-dir={profile}", "--allow-file-access-from-files",
            "--no-pdf-header-footer", "--generate-pdf-document-outline=false",
            f"--print-to-pdf={out}", html_path.as_uri()]
    # Linux: root can't use Chrome's sandbox, and the headless shell shipped with FIT can't set up its
    # own on many distros (Ubuntu 24.04+ restricts it). It only ever opens FIT's own local page.
    if sys.platform.startswith("linux") and (os.geteuid() == 0 or (shell and settings.is_desktop)):
        args.insert(1, "--no-sandbox")
    flags = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW
    return subprocess.run(args, capture_output=True, timeout=180, creationflags=flags)


def _chromium_pdf(html: str) -> bytes:
    global _working_engine
    if EXTERNAL_ENGINE:
        with tempfile.TemporaryDirectory(prefix="fit-pdf-") as tmp:
            page, out = Path(tmp) / "page.html", Path(tmp) / "out.pdf"
            page.write_text(html, encoding="utf-8")
            EXTERNAL_ENGINE(str(page), str(out))
            if not (out.exists() and out.stat().st_size > 0):
                raise PdfError(f"{EXTERNAL_ENGINE_NAME} made no PDF.")
            return out.read_bytes()
    candidates = browser_candidates()
    if not candidates:
        raise PdfError("Making PDFs needs Microsoft Edge, Google Chrome or Chromium, and none was found.")
    if _working_engine in candidates:
        candidates.remove(_working_engine)
        candidates.insert(0, _working_engine)
    problems = []
    with tempfile.TemporaryDirectory(prefix="fit-pdf-") as tmp:
        t = Path(tmp)
        page = t / "page.html"
        page.write_text(html, encoding="utf-8")
        for i, exe in enumerate(candidates):
            out = t / f"out{i}.pdf"
            try:
                r = _run_engine(exe, page, out, t / f"profile{i}")
            except subprocess.TimeoutExpired:
                problems.append(f"{Path(exe).name}: took too long")
                log.warning("PDF engine %s took too long", exe)
                continue
            except OSError as exc:
                problems.append(f"{Path(exe).name}: {exc}")
                log.warning("PDF engine %s could not start: %s", exe, exc)
                continue
            if out.exists() and out.stat().st_size > 0:
                if _working_engine != exe:
                    log.info("PDF engine in use: %s", exe)
                    _working_engine = exe
                return out.read_bytes()
            detail = " | ".join(x.strip().splitlines()[-1] for x in
                                ((r.stderr or b"").decode("utf-8", "replace"),
                                 (r.stdout or b"").decode("utf-8", "replace")) if x.strip()) or "no message"
            problems.append(f"{Path(exe).name}: exit code {r.returncode}, {detail[:200]}")
            log.warning("PDF engine %s made no PDF (exit code %s): %s", exe, r.returncode, detail[:500])
    raise PdfError("No PDF engine could make the PDF (" + "; ".join(problems) + "). "
                   "If this is a work computer, its policies may block Edge from making PDFs.")


def photo_box(photo, for_browser: bool = False):
    """Source and exact size (pt) that fits the photo inside the box without cropping."""
    from . import media
    path = settings.media_dir / photo.display_path
    try:
        data = media.read_file(path)
        with Image.open(io.BytesIO(data)) as im:
            w, h = im.size
    except Exception:  # noqa: BLE001
        return None
    scale = min(PHOTO_BOX_W / w, PHOTO_BOX_H / h)
    if for_browser:
        src = f"/media/{photo.display_path}"
    else:
        folder = _photo_dir.get()
        if folder is None:                      # (not inside _render) – shouldn't happen
            return None
        copy = folder / f"p{photo.id}_{path.name}"
        copy.write_bytes(data)
        src = copy.as_uri()
    return {"src": src, "w": round(w * scale, 1), "h": round(h * scale, 1)}


def datasheet_filename(f: Firearm, no_price: bool) -> str:
    return safe_filename(f.title) + (" - NP" if no_price else "") + ".pdf"


def unique_filenames(firearms: list[Firearm], no_price: bool) -> list[str]:
    """Two firearms with the same make/model get their record number appended."""
    names = [datasheet_filename(f, no_price) for f in firearms]
    dupes = {n for n in names if names.count(n) > 1}
    out = []
    for f, n in zip(firearms, names):
        if n in dupes:
            n = n[:-4] + f" ({f.record_number}).pdf"
        out.append(n)
    return out


def datasheets(firearms: list[Firearm], no_price: bool) -> bytes:
    return _render("pdf/datasheet.html", firearms=firearms, no_price=no_price)


def summary_list(firearms: list[Firearm]) -> bytes:
    total = sum((f.total_cost or Decimal("0")) for f in firearms)
    return _render("pdf/summary.html", firearms=firearms, total=total)


# ---- the same layouts as web pages, for the browser's Print dialog ----------
def datasheets_html(firearms: list[Firearm], no_price: bool) -> str:
    return _html("pdf/datasheet.html", True, firearms=firearms, no_price=no_price)


def summary_html(firearms: list[Firearm]) -> str:
    total = sum((f.total_cost or Decimal("0")) for f in firearms)
    return _html("pdf/summary.html", True, firearms=firearms, total=total)


# ---- accessory datasheets (4.1) -----------------------------------------------------
def accessory_title(a) -> str:
    extra = " ".join(x for x in (a.manufacturer, a.model) if x)
    return a.name + (f" - {extra}" if extra and extra.lower() not in a.name.lower() else "")


def accessory_filename(a, no_price: bool) -> str:
    return safe_filename("Accessory - " + accessory_title(a))[:150] + (" - NP" if no_price else "") + ".pdf"


def accessory_datasheets(accessories, no_price: bool) -> bytes:
    return _render("pdf/accessory_datasheet.html", accessories=accessories, no_price=no_price)


def accessory_datasheets_html(accessories, no_price: bool) -> str:
    return _html("pdf/accessory_datasheet.html", True, accessories=accessories, no_price=no_price)


# ---- accessories list ---------------------------------------------------------------
def accessories_title(category, label: str = "") -> str:
    return "Accessories" + (f" – {label}" if label else f" – {category}" if category else "")


def accessories_filename(category, label: str = "") -> str:
    text = label.replace("“", "").replace("”", "").replace("·", "-") if label else (category or "All")
    return safe_filename(("Accessories - " + text)[:120]) + ".pdf"


def _acc_ctx(rows, category, label=""):
    total = sum((r["cost"] or Decimal("0")) for r in rows)
    return {"rows": rows, "category": category, "total": total, "label": label,
            "title": accessories_title(category, label)}


def accessories_list(rows, category=None, label: str = "") -> bytes:
    return _render("pdf/accessories.html", **_acc_ctx(rows, category, label))


def accessories_html(rows, category=None, label: str = "") -> str:
    return _html("pdf/accessories.html", True, **_acc_ctx(rows, category, label))


# ---- ammo reports (4.5) -----------------------------------------------------------------
NO_CALIBER = "(no caliber / gauge)"


def ammo_groups(items) -> list[dict]:
    """Ammo by caliber / gauge, in the Calibers list's order (entries without one last); within a caliber
    by brand, then load."""
    groups: dict = {}
    for a in items:
        c = a.caliber
        key = (0, c.sort_order or 0, c.name.lower()) if c else (1, 0, "")
        g = groups.setdefault(key, {"name": c.name if c else NO_CALIBER, "rows": [], "total": 0})
        g["rows"].append(a)
        g["total"] += a.quantity or 0
    out = [groups[k] for k in sorted(groups)]
    for g in out:
        g["rows"].sort(key=lambda a: ((a.brand or "~").lower(), (a.load or "~").lower()))
    return out


def ammo_title(caliber_name: str = "") -> str:
    return "Ammo List" + (f" – {caliber_name}" if caliber_name else "")


def ammo_filename(caliber_name: str = "") -> str:
    return safe_filename(("Ammo List" + (f" - {caliber_name}" if caliber_name else ""))[:120]) + ".pdf"


def _ammo_ctx(items, caliber_name=""):
    groups = ammo_groups(items)
    return {"groups": groups, "title": ammo_title(caliber_name), "entries": len(items),
            "total": sum(g["total"] for g in groups)}


def ammo_list(items, caliber_name: str = "") -> bytes:
    return _render("pdf/ammo.html", **_ammo_ctx(items, caliber_name))


def ammo_list_html(items, caliber_name: str = "") -> str:
    return _html("pdf/ammo.html", True, **_ammo_ctx(items, caliber_name))


def ammo_summary(items) -> bytes:
    return _render("pdf/ammo_summary.html", **_ammo_ctx(items))


def ammo_summary_html(items) -> str:
    return _html("pdf/ammo_summary.html", True, **_ammo_ctx(items))


# ---- report 16: Total Valuation (4.7) ----------------------------------------------------
def _valuation_ctx(db):
    from . import inventory
    active = inventory.all_firearms(db, status="active")
    return {**inventory.valuation(db, active), "count": len(active)}


def valuation(db) -> bytes:
    return _render("pdf/valuation.html", **_valuation_ctx(db))


def valuation_html(db) -> str:
    return _html("pdf/valuation.html", True, **_valuation_ctx(db))

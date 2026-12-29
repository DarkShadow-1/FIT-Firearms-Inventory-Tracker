import logging
from pathlib import Path

from fastapi import FastAPI
from .services import pdf as pdf_service
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from . import APP_NAME, __version__
from . import auth
from .config import settings
from .db import SessionLocal
from .lookups import seed_defaults
from .routes import (accessories, accessory_photos, admin, ammo, bulk, dashboard, firearms, imports, lists, photos,
                     reports, transfer)
from .routes import desktop as desktop_routes
from .routes import help as help_routes
from .routes import search as search_routes
from .services import backup

log = logging.getLogger("fit")

settings.check()
settings.ensure_dirs()

app = FastAPI(title=APP_NAME, version=__version__, docs_url=None, redoc_url=None,
              openapi_url=None)

# Order matters: the session middleware must wrap the auth check.
app.middleware("http")(auth.auth_middleware)
# CSRF tokens: inside the session middleware (it needs the session), outside the auth check
from .csrf import CSRFMiddleware  # noqa: E402
app.add_middleware(CSRFMiddleware)
app.add_middleware(SessionMiddleware, secret_key=settings.session_secret,
                   session_cookie="fit_session", same_site="strict",
                   https_only=settings.secure_cookies,
                   max_age=8 * 24 * 3600)   # how long a sign-in lasts is checked in auth (Admin setting)
# desktop browser mode: only the browser tab FIT opened may use it (see desktop_gate)
from .desktop_gate import DesktopGateMiddleware  # noqa: E402
app.add_middleware(DesktopGateMiddleware)
# outermost: security headers on every response, including errors and redirects
from .security import headers_middleware  # noqa: E402
app.middleware("http")(headers_middleware)

app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "static")), name="static")
# /media/… (photos) is served by photos.media_router: the files are encrypted on disk.


@app.exception_handler(pdf_service.PdfError)
async def pdf_error(request, exc):
    """PDF problems: a plain message (shown by the desktop app and the browser) instead of a crash."""
    from fastapi.responses import PlainTextResponse
    return PlainTextResponse(f"Could not make the PDF: {exc}", status_code=503)

for r in (auth.router, dashboard.router, firearms.router, photos.router, lists.router,
          ammo.router, accessories.router, accessory_photos.router, reports.router, imports.router, admin.router,
          transfer.router, help_routes.router, search_routes.router, photos.media_router,
          bulk.router, desktop_routes.router):
    app.include_router(r)


@app.get("/healthz", include_in_schema=False)
def healthz():
    return PlainTextResponse("ok")


@app.on_event("startup")
def _startup() -> None:
    with SessionLocal() as db:
        seed_defaults(db)
        from .services import keycheck
        keycheck.check(db)
        try:
            from .services import media
            n = media.encrypt_all_media()     # photos/documents not yet encrypted (upgrade, restore)
            if n:
                from .audit import log_event
                log_event(db, "media-encrypt", f"Encrypted {n} photo and document file{'s' if n != 1 else ''}")
                db.commit()
        except Exception:  # noqa: BLE001
            db.rollback()
            logging.getLogger("fit").exception("Encrypting photos and documents failed")
        try:
            from .services import media
            media.clean_photos_once(db)       # one time: remove GPS location from stored photos
        except Exception:  # noqa: BLE001
            logging.getLogger("fit").exception("Removing photo locations failed")
        try:
            from .services import history
            history.backfill_once(db)         # one time: accessory history from the audit log
        except Exception:  # noqa: BLE001
            db.rollback()
            logging.getLogger("fit").exception("Building accessory history failed")
    backup.start_scheduler()
    from .services import updates
    updates.start_checker()

"""3.2: the shared-code hooks the Android app uses, and the Android help text.
Run:  python tests/release_320_test.py        (fresh SQLite database, Android wording)"""
import os
import re
import sys
import tempfile
from pathlib import Path

tmp = tempfile.mkdtemp(prefix="fit-320-")
os.environ.update({"DATABASE_URL": f"sqlite:///{tmp}/fit.db", "FIT_EDITION": "android",
                   "FIT_SESSION_SECRET": "s" * 40, "FIT_ENCRYPTION_KEY": "k" * 40,
                   "FIT_DATA_DIR": f"{tmp}/data", "FIT_BACKUP_DIR": f"{tmp}/bk", "FIT_BACKUPS_ENABLED": "false",
                   "FIT_SECURE_COOKIES": "false", "FIT_PDF_ENGINE": "chromium"})
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).parent))
from csrf_client import TestClient  # noqa: E402

from app.db import SessionLocal, init_database  # noqa: E402
init_database()
from app.main import app  # noqa: E402
from app.models import Firearm  # noqa: E402
from app.services import media, pdf  # noqa: E402

fails = []


def ok(cond, msg):
    print(("  PASS " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)


c = TestClient(app, base_url="http://testserver")
c.post("/setup", data={"signin_switch": "1", "username": "dave", "password": "correct-horse", "confirm": "correct-horse"})
with SessionLocal() as db:
    db.add(Firearm(record_number="T-320", model="G19"))
    db.commit()
    fid = db.query(Firearm).first().id

# PDF engine supplied by the app (the Android app's web engine)
made = []


def fake_engine(html_path, pdf_path):
    made.append(Path(html_path).read_text(encoding="utf-8"))
    Path(pdf_path).write_bytes(b"%PDF-1.7 fake")


pdf.EXTERNAL_ENGINE = fake_engine
ok(pdf.find_browser() == "Android WebView", "find_browser names the app's engine")
r = c.get(f"/reports/datasheet/{fid}.pdf")
ok(r.status_code == 200 and r.content.startswith(b"%PDF"), "a datasheet PDF comes from the app's engine")
ok(made and "G19" in made[0], "the engine got the datasheet page")
pdf.EXTERNAL_ENGINE = None

# HEIC support is reported (pi-heif is installed in every edition)
ok(media.HEIC_SUPPORTED, "HEIC support on")

# fit.js: Print hands over to the app when the app offers print_url
js = (ROOT / "app/static/fit.js").read_text(encoding="utf-8")
ok("desktop().print_url" in js, "fit.js uses the app's print_url")

# Android wording
h = c.get("/help").text
for want in ("Android app notes", "How the Android app works", "Uninstalling FIT deletes it",
             "FIT-…-android.apk", "Android Keystore"):
    ok(want in h, f"help: {want}")
ok("FileVault" not in h and "Credential Manager entry" not in h, "help: no other system's wording")

# documents folder can be set by the app (desktop launcher)
sys.path.insert(0, str(ROOT / "desktop"))
os.environ["FIT_DOCUMENTS_DIR"] = f"{tmp}/Documents"
import fit_desktop  # noqa: E402
ok(Path(fit_desktop.documents_dir()) == Path(tmp) / "Documents", "FIT_DOCUMENTS_DIR sets the documents folder")

print("\nALL PASSED" if not fails else f"\n{len(fails)} FAILED")
sys.exit(1 if fails else 0)

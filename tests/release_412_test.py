"""4.1.2: Admin → Restore opens only a .fit file that is really in the backup folder – the name sent by the
form is looked up in the folder's own list, so other names and paths are refused.
Run:  python tests/release_412_test.py        (fresh SQLite database)"""
import os
import sys
import tempfile
from pathlib import Path

tmp = tempfile.mkdtemp(prefix="fit-412-")
os.environ.update({"DATABASE_URL": f"sqlite:///{tmp}/fit.db", "FIT_EDITION": "docker",
                   "FIT_SESSION_SECRET": "s" * 40, "FIT_ENCRYPTION_KEY": "k" * 40,
                   "FIT_DATA_DIR": f"{tmp}/data", "FIT_BACKUP_DIR": f"{tmp}/bk", "FIT_BACKUPS_ENABLED": "false",
                   "FIT_SECURE_COOKIES": "false", "FIT_UPDATE_CHECK": "0", "FIT_BACKUP_PASSWORD": "test-backup-password"})
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
from csrf_client import TestClient  # noqa: E402

from app.db import SessionLocal, init_database  # noqa: E402
init_database()
from app.config import settings  # noqa: E402
from app.main import app  # noqa: E402
from app.services import backup, transfer  # noqa: E402

fails = []


def ok(cond, msg):
    print(("  PASS " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)


c = TestClient(app, base_url="http://testserver")
c.post("/setup", data={"signin_switch": "1", "username": "dave", "password": "correct-horse", "confirm": "correct-horse"})

bk = Path(settings.backup_dir); bk.mkdir(parents=True, exist_ok=True)
with SessionLocal() as db:
    transfer.export_file(db, settings.backup_password, bk / "FIT-backup-test.fit")
outside = Path(tmp) / "outside.fit"
with SessionLocal() as db:
    transfer.export_file(db, settings.backup_password, outside)
(bk / "notes.txt").write_text("x")

ok([f.name for f in backup.fit_files()] == ["FIT-backup-test.fit"], "fit_files lists only the .fit file in the folder")

r = c.post("/admin/restore", data={"name": "FIT-backup-test.fit"}, follow_redirects=False)
ok(r.status_code in (302, 303) and "/admin/transfer/import/" in r.headers.get("location", ""),
   "a backup in the folder opens on the import screen")

for bad in ("../outside.fit", str(outside), "..\\outside.fit", "notes.txt", "missing.fit", ""):
    r = c.post("/admin/restore", data={"name": bad}, follow_redirects=False)
    loc = r.headers.get("location", "")
    ok(r.status_code in (302, 303) and loc.endswith("/admin"), f"refused: {bad!r}")

print("FAILED: " + "; ".join(fails) if fails else "All 4.1.2 checks passed")
sys.exit(1 if fails else 0)

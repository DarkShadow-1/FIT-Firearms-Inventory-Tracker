"""4.6.2: a serial number of "N/A" (any capitals or spaces) means "no serial number": it's skipped by the
duplicate checks (the warning when saving, Admin → Duplicate serial numbers, the import preview), like a
blank field, but is still stored and shown as typed, and search still finds it.
Run:  python tests/release_462_test.py        (fresh SQLite database)"""
import os
import sys
import tempfile

tmp = tempfile.mkdtemp(prefix="fit-462-")
os.environ.update({"DATABASE_URL": f"sqlite:///{tmp}/fit.db", "FIT_EDITION": "docker",
                   "FIT_SESSION_SECRET": "s" * 40, "FIT_ENCRYPTION_KEY": "k" * 40,
                   "FIT_DATA_DIR": f"{tmp}/data", "FIT_BACKUP_DIR": f"{tmp}/bk", "FIT_BACKUPS_ENABLED": "false",
                   "FIT_SECURE_COOKIES": "false", "FIT_UPDATE_CHECK": "0", "FIT_BACKUP_PASSWORD": "test-backup-password"})
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from csrf_client import TestClient  # noqa: E402

from app.db import SessionLocal, init_database  # noqa: E402
init_database()
from app.main import app  # noqa: E402
from app.models import Accessory  # noqa: E402
from app.services import serials  # noqa: E402

fails = []


def ok(cond, msg):
    print(("  PASS " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)


for v in ("N/A", "n/a", " N / A ", "N/a"):
    ok(serials.no_serial(v) and serials.normalize(v) == "", f"{v!r} = no serial number")
for v in ("NA", "N-A", "NA123", "N/A1", "", None):
    ok(not serials.no_serial(v), f"{v!r} is not treated as N/A")
ok(serials.normalize("NA") == "NA", "plain NA is still compared as a serial")

c = TestClient(app, base_url="http://testserver")
c.post("/setup", data={"signin_switch": "1", "username": "dave", "password": "correct-horse", "confirm": "correct-horse"})
for name, sn in (("Sling", "N/A"), ("Holster", "n/a"), ("Bipod", " N / A ")):
    r = c.post("/accessories", data={"name": name, "serial_number": sn, "quantity": "1"})
    ok("already used" not in r.text.lower() and "Save anyway" not in r.text, f"adding {name} with {sn!r}: no duplicate warning")
with SessionLocal() as db:
    ok(db.query(Accessory).count() == 3, "all three saved")
    ok(sorted(a.serial_number for a in db.query(Accessory)) == sorted(["N/A", "n/a", "N / A"]), "stored as typed")
    ok(serials.duplicate_groups(db) == [], "Admin: no duplicate serial numbers listed")
about = c.get("/admin").text
ok("No serial number is used twice." in about, "Admin page says no duplicates")
ok("N/A" in c.get("/accessories").text, "N/A still shown in the list")

# real duplicates are still caught
c.post("/accessories", data={"name": "Optic A", "serial_number": "AB-123", "quantity": "1"})
r = c.post("/accessories", data={"name": "Optic B", "serial_number": "ab123", "quantity": "1"})
with SessionLocal() as db:
    groups = serials.duplicate_groups(db) if db.query(Accessory).filter_by(name="Optic B").count() else None
ok("AB-123" in r.text or (groups and len(groups) == 1), "a real duplicate serial is still flagged")

# the note under every serial number field
NOTE = "No serial number? Leave it blank or type N/A"
with SessionLocal() as db:
    aid = db.query(Accessory).first().id
ok(c.get("/accessories").text.count(NOTE) >= 1, "note under Serial number on Add accessory")
ok(NOTE in c.get(f"/accessories/{aid}/edit").text, "… on the accessory Edit screen")
ok(c.get("/firearms/new").text.count(NOTE) == 3, "… under the firearm, sight / scope and light / laser serials")

print("FAILED: " + "; ".join(fails) if fails else "All 4.6.2 checks passed")
sys.exit(1 if fails else 0)

"""4.1.3: Ammo → Quick adjust. Apply with an empty or non-number box changes nothing (it used to blank the
entry); a number adds or subtracts; Save still saves the row; a form without the row's fields saves nothing.
Run:  python tests/release_413_test.py        (fresh SQLite database)"""
import os
import sys
import tempfile

tmp = tempfile.mkdtemp(prefix="fit-413-")
os.environ.update({"DATABASE_URL": f"sqlite:///{tmp}/fit.db", "FIT_EDITION": "docker",
                   "FIT_SESSION_SECRET": "s" * 40, "FIT_ENCRYPTION_KEY": "k" * 40,
                   "FIT_DATA_DIR": f"{tmp}/data", "FIT_BACKUP_DIR": f"{tmp}/bk", "FIT_BACKUPS_ENABLED": "false",
                   "FIT_SECURE_COOKIES": "false", "FIT_UPDATE_CHECK": "0", "FIT_BACKUP_PASSWORD": "test-backup-password"})
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from csrf_client import TestClient  # noqa: E402

from app.db import SessionLocal, init_database  # noqa: E402
init_database()
from app.main import app  # noqa: E402
from app.models import Ammo, AmmoBrand, AmmoLoad, Caliber, Location  # noqa: E402

fails = []


def ok(cond, msg):
    print(("  PASS " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)


c = TestClient(app, base_url="http://testserver")
c.post("/setup", data={"signin_switch": "1", "username": "dave", "password": "correct-horse", "confirm": "correct-horse"})
with SessionLocal() as db:
    cal = Caliber(name="9mm"); loc = Location(name="Safe")
    fed, win = AmmoBrand(name="Federal"), AmmoBrand(name="Winchester")
    fmj, l115 = AmmoLoad(name="124gr FMJ"), AmmoLoad(name="115gr")
    db.add_all([cal, loc, fed, win, fmj, l115]); db.commit()
    cid, lid, fed, win, fmj, l115 = cal.id, loc.id, fed.id, win.id, fmj.id, l115.id

c.post("/ammo", data={"caliber_id": cid, "brand_id": fed, "load_id": fmj, "quantity": "100",
                      "location_id": lid, "notes": "range"})
with SessionLocal() as db:
    aid = db.query(Ammo).one().id


def row():
    with SessionLocal() as db:
        a = db.get(Ammo, aid)
        return (a.caliber_id, a.brand, a.load, a.quantity, a.location_id, a.notes)


start = (cid, "Federal", "124gr FMJ", 100, lid, "range")
ok(row() == start, "added: 100 rounds of 9mm Federal")
for bad in ("", "  ", "abc", "0"):
    r = c.post(f"/ammo/{aid}", data={"adjust": bad})
    ok(row() == start, f"Apply with {bad!r} leaves the entry as it was")
c.post(f"/ammo/{aid}", data={"adjust": "-30"})
ok(row()[3] == 70, "Apply -30 → 70 rounds, rest unchanged" ) ; ok(row()[:3] == start[:3], "… caliber/brand/load kept")
c.post(f"/ammo/{aid}", data={"adjust": "50"})
ok(row()[3] == 120, "Apply 50 → 120 rounds")
c.post(f"/ammo/{aid}", data={"adjust": "-500"})
ok(row()[3] == 0, "can't go below 0")
c.post(f"/ammo/{aid}", data={})
ok(row()[:3] == start[:3], "an empty form saves nothing")
c.post(f"/ammo/{aid}", data={"caliber_id": cid, "brand_id": win, "load_id": l115, "quantity": "250",
                             "location_id": lid, "notes": ""})
ok(row() == (cid, "Winchester", "115gr", 250, lid, None), "Save still saves the whole row")
page = c.get("/ammo").text
ok('name="adjust"' in page and "250" in page, "ammo page shows the entry")

print("FAILED: " + "; ".join(fails) if fails else "All 4.1.3 checks passed")
sys.exit(1 if fails else 0)

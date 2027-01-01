"""4.6.1: on the Ammo page, Caliber / Gauge and Location have "+ Add new…" (on the Add form and every row),
like Brand and Load; a hidden caliber or location stays selected on the entries that use it.
Run:  python tests/release_461_test.py        (fresh SQLite database)"""
import os
import re
import sys
import tempfile

tmp = tempfile.mkdtemp(prefix="fit-461-")
os.environ.update({"DATABASE_URL": f"sqlite:///{tmp}/fit.db", "FIT_EDITION": "docker",
                   "FIT_SESSION_SECRET": "s" * 40, "FIT_ENCRYPTION_KEY": "k" * 40,
                   "FIT_DATA_DIR": f"{tmp}/data", "FIT_BACKUP_DIR": f"{tmp}/bk", "FIT_BACKUPS_ENABLED": "false",
                   "FIT_SECURE_COOKIES": "false", "FIT_UPDATE_CHECK": "0", "FIT_BACKUP_PASSWORD": "test-backup-password"})
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from csrf_client import TestClient  # noqa: E402

from app.db import SessionLocal, init_database  # noqa: E402
init_database()
from app.main import app  # noqa: E402
from app.models import Ammo, Caliber, Location  # noqa: E402

fails = []


def ok(cond, msg):
    print(("  PASS " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)


c = TestClient(app, base_url="http://testserver")
c.post("/setup", data={"signin_switch": "1", "username": "dave", "password": "correct-horse", "confirm": "correct-horse"})
page = c.get("/ammo").text
add = page.split("<h3>Add ammo</h3>")[1].split("</form>")[0]
for slug, name in (("calibers", "caliber_id"), ("locations", "location_id"), ("ammo-brands", "brand_id"),
                   ("ammo-loads", "load_id")):
    sel = re.search(rf'<select\s+name="{name}"[^>]*data-quickadd="{slug}"[^>]*>(.*?)</select>', add, re.S)
    ok(sel and "+ Add new…" in sel.group(1), f"Add ammo: {name} has + Add new…")

cal = c.post("/lists/calibers/quick-add", data={"name": "6.5 Creedmoor"}).json()
loc = c.post("/lists/locations/quick-add", data={"name": "Range bag"}).json()
ok(cal["name"] == "6.5 Creedmoor" and loc["name"] == "Range bag", "+ Add new… adds a caliber and a location")
c.post("/ammo", data={"caliber_id": cal["id"], "location_id": loc["id"], "quantity": "60"})
with SessionLocal() as db:
    a = db.query(Ammo).one()
    aid = a.id
    ok((a.caliber.name, a.location.name, a.quantity) == ("6.5 Creedmoor", "Range bag", 60), "added with them")
page = c.get("/ammo").text
row = page.split(f'id="ammo-{aid}"')[1].split("</tr>")[0]
ok(f'data-quickadd="calibers"' in row and 'data-quickadd="locations"' in row, "each row: + Add new… too")
ok(re.search(rf'<option value="{cal["id"]}" selected>6.5 Creedmoor', row) and
   re.search(rf'<option value="{loc["id"]}" selected>Range bag', row), "row shows its caliber and location")

with SessionLocal() as db:                 # hide both in Lists
    db.get(Caliber, cal["id"]).active = False
    db.get(Location, loc["id"]).active = False
    db.commit()
page = c.get("/ammo").text
row = page.split(f'id="ammo-{aid}"')[1].split("</tr>")[0]
ok(re.search(rf'<option value="{cal["id"]}" selected>', row) and re.search(rf'<option value="{loc["id"]}" selected>', row),
   "hidden caliber / location still selected on the entry using it (Save won't blank it)")

print("FAILED: " + "; ".join(fails) if fails else "All 4.6.1 checks passed")
sys.exit(1 if fails else 0)

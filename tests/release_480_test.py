"""4.8: accessory categories have "Is this a Sight / Scope" and "Is this a Light / Laser"; the dashboard and the
Total Valuation Report count those accessories' price under Sights / scopes and Lights / lasers (linked or not)
instead of under the accessories. Existing categories are ticked by name when FIT updates.
Run:  python tests/release_480_test.py        (fresh SQLite database)"""
import os
import re
import sys
import tempfile
from decimal import Decimal as M

tmp = tempfile.mkdtemp(prefix="fit-480-")
os.environ.update({"DATABASE_URL": f"sqlite:///{tmp}/fit.db", "FIT_EDITION": "docker",
                   "FIT_SESSION_SECRET": "s" * 40, "FIT_ENCRYPTION_KEY": "k" * 40,
                   "FIT_DATA_DIR": f"{tmp}/data", "FIT_BACKUP_DIR": f"{tmp}/bk", "FIT_BACKUPS_ENABLED": "false",
                   "FIT_SECURE_COOKIES": "false", "FIT_UPDATE_CHECK": "0", "FIT_BACKUP_PASSWORD": "test-backup-password"})
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
from csrf_client import TestClient  # noqa: E402

fails = []


def ok(cond, msg):
    print(("  PASS " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)


# 1. A FIT 4.7 database: categories without the boxes → ticked by name on update
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
import sqlalchemy as sa  # noqa: E402
from app.config import settings  # noqa: E402
from app import db as dbmod  # noqa: E402
from app.models import Base  # noqa: E402

cfg = Config(os.path.join(ROOT, "alembic.ini"))
cfg.set_main_option("script_location", os.path.join(ROOT, "migrations"))
cfg.set_main_option("sqlalchemy.url", settings.database_url)
cfg.attributes["configure_logger"] = False
Base.metadata.create_all(dbmod.engine)
with dbmod.engine.begin() as c:
    c.execute(sa.text("DROP TABLE accessory_categories"))
    c.execute(sa.text("CREATE TABLE accessory_categories (id INTEGER PRIMARY KEY, name VARCHAR(200) NOT NULL, "
                      "active BOOLEAN NOT NULL, sort_order INTEGER NOT NULL, UNIQUE (name))"))
    for n in ("Optic", "Red Dot", "Weapon Light", "Laser", "Magazine", "Scope Rings Sight"):
        c.execute(sa.text("INSERT INTO accessory_categories (name, active, sort_order) VALUES (:n, 1, 0)"), {"n": n})
command.stamp(cfg, "0012")
dbmod.init_database()
from app.db import SessionLocal  # noqa: E402
from app.models import Accessory, AccessoryCategory, Firearm  # noqa: E402
from app.services import inventory, transfer  # noqa: E402
with SessionLocal() as db:
    got = {c.name: (c.is_sight, c.is_light) for c in db.query(AccessoryCategory)}
ok(got["Optic"] == (True, False) and got["Red Dot"] == (True, False) and got["Scope Rings Sight"] == (True, False),
   "update: Optic / Red Dot / … Sight ticked as Sight / Scope")
ok(got["Weapon Light"] == (False, True) and got["Laser"] == (False, True), "update: Light / Laser ticked")
ok(got["Magazine"] == (False, False), "update: others left unticked")

# 2. Lists screen: the two boxes on Add and on every row; Save changes them
from app.main import app  # noqa: E402
c = TestClient(app, base_url="http://testserver")
c.post("/setup", data={"signin_switch": "1", "username": "dave", "password": "correct-horse", "confirm": "correct-horse"})
page = c.get("/lists/accessory-categories").text
add = page.split("Add an entry")[1].split("</form>")[0]
ok('name="is_sight"' in add and 'name="is_light"' in add and "Is this a Sight / Scope" in add
   and "Is this a Light / Laser" in add, "Lists → Accessory Category: both boxes on Add")
ok(page.count('type="checkbox" name="is_sight"') == 7 and page.count('type="checkbox" name="is_light"') == 7,
   "… and on every entry")
ok('name="is_sight"' not in c.get("/lists/calibers").text, "other lists don't get them")
c.post("/lists/accessory-categories/add", data={"name": "Magnifier", "flags": "1", "is_sight": "on"})
with SessionLocal() as db:
    mag = db.query(AccessoryCategory).filter_by(name="Magnifier").one()
    ok((mag.is_sight, mag.is_light) == (True, False), "Add with Sight / Scope ticked")
    magz = db.query(AccessoryCategory).filter_by(name="Magazine").one()
c.post(f"/lists/accessory-categories/{magz.id}", data={"name": "Magazine", "sort_order": "0", "active": "on",
                                                       "flags": "1", "is_light": "on"})
with SessionLocal() as db:
    ok(db.get(AccessoryCategory, magz.id).is_light, "Save ticks a box")
c.post(f"/lists/accessory-categories/{magz.id}", data={"name": "Magazine", "sort_order": "0", "active": "on", "flags": "1"})
with SessionLocal() as db:
    ok(not db.get(AccessoryCategory, magz.id).is_light, "Save unticks it")

# 3. + Add new… dialog
page = c.get("/accessories").text
ok('id="qa-flags-row"' in page and 'id="qa-is_sight"' in page and 'id="qa-is_light"' in page,
   "+ Add new… dialog has the two boxes")
r = c.post("/lists/accessory-categories/quick-add", data={"name": "IR Illuminator", "flags": "1", "is_light": "on"}).json()
ok(r["is_light"] is True and r["is_sight"] is False, "+ Add new… saves them")
r = c.post("/lists/accessory-categories/quick-add", data={"name": "Optic", "flags": "1"}).json()
ok(r["is_sight"] is True, "+ Add new… of an existing name doesn't untick it")

# 4. The valuation
with SessionLocal() as db:
    cat = {x.name: x.id for x in db.query(AccessoryCategory)}
    f = Firearm(record_number="001", model="G19", price_paid=M("500.00"), optic_name="Slot dot", optic_cost=M("100.00"),
                is_sold=False, cr_eligible=False)
    sold = Firearm(record_number="002", model="Sold", price_paid=M("400.00"), is_sold=True, cr_eligible=False)
    db.add_all([f, sold]); db.flush()
    db.add_all([Accessory(name="RMR (on gun)", category_id=cat["Optic"], cost=M("450.00"), firearm_id=f.id),
                Accessory(name="TLR-1 (on gun)", category_id=cat["Weapon Light"], cost=M("150.00"), firearm_id=f.id),
                Accessory(name="Mags", category_id=cat["Magazine"], cost=M("25.00"), quantity=4, firearm_id=f.id),
                Accessory(name="Spare dot (storage)", category_id=cat["Red Dot"], cost=M("300.00")),
                Accessory(name="Spare laser (storage)", category_id=cat["Laser"], cost=M("80.00"), quantity=2),
                Accessory(name="Bag (storage)", cost=M("60.00")),
                Accessory(name="Dot on sold", category_id=cat["Optic"], cost=M("999.00"), firearm_id=sold.id)])
    db.commit()
    v = inventory.valuation(db)
rows = {r["label"]: (r["count"], r["cost"]) for r in v["rows"]}
ok(rows["Sights / scopes"] == (3, M("850.00")), f"Sights / scopes: firearm's sight + the sight accessories {rows['Sights / scopes']}")
ok(rows["Lights / lasers"] == (3, M("310.00")), f"Lights / lasers: the light and laser accessories {rows['Lights / lasers']}")
ok(rows["Linked accessories"] == (4, M("100.00")), f"Linked accessories: only the others {rows['Linked accessories']}")
ok(rows["Unlinked accessories"] == (1, M("60.00")), f"Unlinked accessories: only the others {rows['Unlinked accessories']}")
ok(v["total"] == M("1820.00"), f"total unchanged by the split (500+850+310+100+60) = {v['total']}")
dash = c.get("/").text.split("Cost of active firearms")[1].split("</table>")[0]
ok("<td>Sights / scopes</td><td class=\"num\">$850.00</td>" in dash and "$1,820.00" in dash, "dashboard shows it")
h = c.get("/reports/print/valuation").text
ok(re.search(r"<td>Sights / scopes</td><td class=\"num\">3</td><td class=\"num\">\$850.00", h)
   and "marked <em>Sight / Scope</em>" in h, "report shows it, with a note")
with SessionLocal() as db:
    mags = db.query(Accessory).filter_by(name="RMR (on gun)").one().id
ok('value="optic" checked' in c.get(f"/accessories/{mags}/install").text or "optic" in c.get(f"/accessories/{mags}/install").text,
   "Install: a Sight / Scope category suggests the sight place")

# 5. Transfer files from before 4.8
data = {"tables": {"accessory_categories": [{"id": 1, "name": "Optic"}, {"id": 2, "name": "Light"}, {"id": 3, "name": "Sling"}]}}
transfer._upgrade_old_rows(data)
t = {r["name"]: (r["is_sight"], r["is_light"]) for r in data["tables"]["accessory_categories"]}
ok(t == {"Optic": (True, False), "Light": (False, True), "Sling": (False, False)}, "older Transfer files: ticked by name")

print("FAILED: " + "; ".join(fails) if fails else "All 4.8.0 checks passed")
sys.exit(1 if fails else 0)

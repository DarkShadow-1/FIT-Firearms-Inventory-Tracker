"""4.2: ammo Brand and Load (grain / type) are drop-down lists. The brands and loads already typed in move
into the lists when FIT updates (same name in any case = one entry); the Ammo page uses drop-downs with
"+ Add new…"; Save / Add / Quick adjust keep working; older Transfer files with text brands still import.
Run:  python tests/release_420_test.py        (fresh SQLite database)"""
import os
import sys
import tempfile
from pathlib import Path

tmp = tempfile.mkdtemp(prefix="fit-420-")
db_url = f"sqlite:///{tmp}/fit.db"
os.environ.update({"DATABASE_URL": db_url, "FIT_EDITION": "docker",
                   "FIT_SESSION_SECRET": "s" * 40, "FIT_ENCRYPTION_KEY": "k" * 40,
                   "FIT_DATA_DIR": f"{tmp}/data", "FIT_BACKUP_DIR": f"{tmp}/bk", "FIT_BACKUPS_ENABLED": "false",
                   "FIT_SECURE_COOKIES": "false", "FIT_UPDATE_CHECK": "0", "FIT_BACKUP_PASSWORD": "test-backup-password"})
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

fails = []


def ok(cond, msg):
    print(("  PASS " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)


# 1. A FIT 4.1 database (migrations up to 0010) with brands and loads typed as text
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
import sqlalchemy as sa  # noqa: E402
from app.config import settings  # noqa: E402
from app import db as dbmod  # noqa: E402

cfg = Config(str(Path(ROOT) / "alembic.ini"))
cfg.set_main_option("script_location", str(Path(ROOT) / "migrations"))
cfg.set_main_option("sqlalchemy.url", settings.database_url)
cfg.attributes["configure_logger"] = False
# (the old migrations need PostgreSQL, so: today's tables, with the ammo table as FIT 4.1 had it)
from app.models import Base  # noqa: E402
Base.metadata.create_all(dbmod.engine)
with dbmod.engine.begin() as conn:
    conn.execute(sa.text("DROP TABLE ammo"))
    conn.execute(sa.text("DROP TABLE ammo_brands"))
    conn.execute(sa.text("DROP TABLE ammo_loads"))
    conn.execute(sa.text("CREATE TABLE ammo (id INTEGER PRIMARY KEY, caliber_id INTEGER REFERENCES calibers(id), "
                         "brand VARCHAR(200), load VARCHAR(200), quantity INTEGER, "
                         "location_id INTEGER REFERENCES locations(id), notes TEXT)"))
command.stamp(cfg, "0010")
with dbmod.engine.begin() as conn:
    conn.execute(sa.text("INSERT INTO calibers (name, active, sort_order) VALUES ('9mm', 1, 0)"))
    for brand, load, q in (("Federal", "124gr FMJ", 100), ("federal ", "124GR  FMJ", 50),
                           ("Winchester", "115gr FMJ", 200), (None, "", 10), ("Hornady", None, 20)):
        conn.execute(sa.text("INSERT INTO ammo (caliber_id, brand, load, quantity) VALUES (1, :b, :l, :q)"),
                     {"b": brand, "l": load, "q": q})

dbmod.init_database()       # → 0011
from app.db import SessionLocal  # noqa: E402
from app.models import Ammo, AmmoBrand, AmmoLoad  # noqa: E402
with SessionLocal() as db:
    brands = sorted(b.name for b in db.query(AmmoBrand))
    loads = sorted(x.name for x in db.query(AmmoLoad))
    rows = sorted((a.brand or '', a.load or '', a.quantity) for a in db.query(Ammo))
ok(brands == ["Federal", "Hornady", "Winchester"], f"brands moved into the list: {brands}")
ok(loads == ["115gr FMJ", "124gr FMJ"], f"loads moved into the list: {loads}")
ok(rows == sorted([("Federal", "124gr FMJ", 100), ("Federal", "124gr FMJ", 50), ("Winchester", "115gr FMJ", 200),
                   ("", "", 10), ("Hornady", "", 20)]), "every entry keeps its brand, load and count")
cols = [c["name"] for c in sa.inspect(dbmod.engine).get_columns("ammo")]
ok("brand" not in cols and "brand_id" in cols and "load_id" in cols, "ammo table now uses the lists")

# 2. The Ammo page
from csrf_client import TestClient  # noqa: E402
from app.main import app  # noqa: E402
c = TestClient(app, base_url="http://testserver")
c.post("/setup", data={"signin_switch": "1", "username": "dave", "password": "correct-horse", "confirm": "correct-horse"})
page = c.get("/ammo").text
ok('data-quickadd="ammo-brands"' in page and 'data-quickadd="ammo-loads"' in page, "Brand and Load are drop-downs")
ok(page.count('data-quickadd="ammo-brands"') == 6, "… on the Add form and on every row")
ok('id="quickadd"' in page and "+ Add new…" in page, "… with + Add new…")
ok('class="field grow"><label>Notes' in page and "fill-last" in page, "Notes fills the rest of its line")
ok('href="/lists/ammo-brands"' in page and 'href="/lists/ammo-loads"' in page, "Edit brands / Edit loads buttons")

r = c.post("/lists/ammo-brands/quick-add", data={"name": "  Speer "})
ok(r.status_code == 200 and r.json()["name"] == "Speer", "+ Add new… adds a brand")
speer = r.json()["id"]
r = c.post("/lists/ammo-loads/quick-add", data={"name": "147gr JHP"})
jhp = r.json()["id"]
c.post("/ammo", data={"caliber_id": "1", "brand_id": speer, "load_id": jhp, "quantity": "50", "notes": "carry"})
with SessionLocal() as db:
    a = db.query(Ammo).filter(Ammo.brand_id == speer).one()
    aid = a.id
    ok((a.brand, a.load, a.quantity, a.notes) == ("Speer", "147gr JHP", 50, "carry"), "Add saves brand and load")
c.post(f"/ammo/{aid}", data={"adjust": "-10"})
c.post(f"/ammo/{aid}", data={"adjust": ""})
with SessionLocal() as db:
    a = db.get(Ammo, aid)
    ok((a.brand, a.load, a.quantity) == ("Speer", "147gr JHP", 40), "Quick adjust still only changes the count")
with SessionLocal() as db:
    fed = db.query(AmmoBrand).filter_by(name="Federal").one().id
c.post(f"/ammo/{aid}", data={"caliber_id": "1", "brand_id": fed, "load_id": "", "quantity": "40", "location_id": "",
                             "notes": ""})
with SessionLocal() as db:
    a = db.get(Ammo, aid)
    ok((a.brand, a.load) == ("Federal", None), "Save changes brand and clears load")
lists = c.get("/lists").text
ok("Ammo Brand" in lists and "Ammo Load (grain / type)" in lists, "both lists on the Lists page")
kind = c.get("/lists/ammo-brands").text
ok("Federal" in kind and "Speer" in kind, "brand list page shows the entries")
ok("Federal" in c.get("/search?q=federal").text, "search finds ammo by brand")

# 3. A Transfer file from before 4.2 (text brand / load) imports into the lists
from app.services import transfer  # noqa: E402
data = {"tables": {"ammo": [{"id": 1, "caliber_id": None, "brand": "PMC", "load": "55gr FMJ", "quantity": 5},
                            {"id": 2, "caliber_id": None, "brand": "pmc", "load": None, "quantity": 6}]}}
transfer._upgrade_old_rows(data)
t = data["tables"]
ok([b["name"] for b in t["ammo_brands"]] == ["PMC"] and [x["name"] for x in t["ammo_loads"]] == ["55gr FMJ"],
   "old Transfer file: text brand/load become list entries")
ok(t["ammo"][0]["brand_id"] == t["ammo"][1]["brand_id"] and "brand" not in t["ammo"][0], "… matched without regard to case")
ok("ammo_brands" in transfer.TABLES and "ammo_loads" in transfer.TABLES, "Transfer carries the new lists")

print("FAILED: " + "; ".join(fails) if fails else "All 4.2.0 checks passed")
sys.exit(1 if fails else 0)

"""4.3: Ammo page search / filters (caliber, brand, load, location) and sortable column headings; Save,
Apply and Delete keep the filters.
Run:  python tests/release_430_test.py        (fresh SQLite database)"""
import os
import re
import sys
import tempfile

tmp = tempfile.mkdtemp(prefix="fit-430-")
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
    n9, n223 = Caliber(name="9mm"), Caliber(name=".223 Rem")
    fed, hor = AmmoBrand(name="Federal"), AmmoBrand(name="Hornady")
    fmj, v55 = AmmoLoad(name="124gr FMJ"), AmmoLoad(name="55gr V-Max")
    safe, bench = Location(name="Safe"), Location(name="Bench")
    db.add_all([n9, n223, fed, hor, fmj, v55, safe, bench]); db.flush()
    rows = [Ammo(caliber_id=n9.id, brand_id=fed.id, load_id=fmj.id, quantity=100, location_id=safe.id, notes="range"),
            Ammo(caliber_id=n9.id, brand_id=hor.id, load_id=fmj.id, quantity=50, location_id=bench.id),
            Ammo(caliber_id=n223.id, brand_id=hor.id, load_id=v55.id, quantity=500, location_id=safe.id, notes="varmint"),
            Ammo(caliber_id=None, brand_id=None, load_id=None, quantity=7)]
    db.add_all(rows); db.commit()
    ids = dict(n9=n9.id, n223=n223.id, fed=fed.id, hor=hor.id, fmj=fmj.id, safe=safe.id, bench=bench.id)
    aid = [r.id for r in rows]


def shown(url):
    page = c.get(url).text
    return {int(x) for x in re.findall(r'<tr id="ammo-(\d+)"', page)}, page


all_rows, page = shown("/ammo")
ok(all_rows == set(aid), "no filter: every entry")
ok('id="ammo-q"' in page and 'name="caliber"' in page and 'name="brand"' in page and 'name="load"' in page
   and 'name="location"' in page, "search box and four filters at the top")
ok('data-sortable="ammo"' in page and page.count("<th data-sort") == 6 and 'data-sort="num">Qty' in page,
   "six sortable headings (Qty sorts as a number)")
ok('data-sort-value="500"' in page, "Qty cells carry their number for sorting")
ok("Showing 4 of 4" in page, "count shown")
ok(shown(f"/ammo?caliber={ids['n9']}")[0] == {aid[0], aid[1]}, "filter by caliber")
ok(shown(f"/ammo?brand={ids['hor']}")[0] == {aid[1], aid[2]}, "filter by brand")
ok(shown(f"/ammo?load={ids['fmj']}&location={ids['safe']}")[0] == {aid[0]}, "load + location together")
ok(shown("/ammo?brand=none")[0] == {aid[3]}, "(none) finds entries without a brand")
ok(shown("/ammo?q=varmint")[0] == {aid[2]}, "search: notes")
ok(shown("/ammo?q=hornady+9mm")[0] == {aid[1]}, "search: every word must match")
ok(shown("/ammo?q=bench")[0] == {aid[1]}, "search: location")
s, page = shown("/ammo?q=nothing-like-this")
ok(not s and "No ammo matches these filters." in page and "Clear filters" in page, "no match: message and Clear filters")
_, page = shown(f"/ammo?caliber={ids['n9']}")
ok(">9mm</div>" in page and ".223 Rem</div>" not in page, "totals follow the filter")

back = f"/ammo?caliber={ids['n9']}"
r = c.post(f"/ammo/{aid[0]}", data={"adjust": "-10", "back": back}, follow_redirects=False)
ok(r.headers["location"] == f"{back}#ammo-{aid[0]}", "Apply returns to the filtered list")
r = c.post(f"/ammo/{aid[0]}", data={"caliber_id": ids["n9"], "brand_id": ids["fed"], "load_id": ids["fmj"],
                                    "quantity": "90", "location_id": ids["safe"], "notes": "range", "back": back},
           follow_redirects=False)
ok(r.headers["location"] == f"{back}#ammo-{aid[0]}", "Save returns to the filtered list")
r = c.post(f"/ammo/{aid[0]}", data={"adjust": "5", "back": "//evil.example/x"}, follow_redirects=False)
ok(r.headers["location"].startswith("/ammo#") or r.headers["location"].startswith("/#"), "back can't leave FIT")
r = c.post(f"/ammo/{aid[3]}/delete", data={"back": back}, follow_redirects=False)
ok(r.headers["location"] == back, "Delete returns to the filtered list")
with SessionLocal() as db:
    ok(db.get(Ammo, aid[0]).quantity == 95 and db.get(Ammo, aid[3]) is None, "changes saved")

print("FAILED: " + "; ".join(fails) if fails else "All 4.3.0 checks passed")
sys.exit(1 if fails else 0)

"""4.4: Import into a FIT that already has firearms adds them with the next free record numbers (the
spreadsheet's numbers are dropped) and changes nothing already there; into an empty FIT the spreadsheet's
numbers are kept as before.
Run:  python tests/release_440_test.py        (fresh SQLite database)"""
import os
import re
import sys
import tempfile

tmp = tempfile.mkdtemp(prefix="fit-440-")
os.environ.update({"DATABASE_URL": f"sqlite:///{tmp}/fit.db", "FIT_EDITION": "docker",
                   "FIT_SESSION_SECRET": "s" * 40, "FIT_ENCRYPTION_KEY": "k" * 40,
                   "FIT_DATA_DIR": f"{tmp}/data", "FIT_BACKUP_DIR": f"{tmp}/bk", "FIT_BACKUPS_ENABLED": "false",
                   "FIT_SECURE_COOKIES": "false", "FIT_UPDATE_CHECK": "0", "FIT_BACKUP_PASSWORD": "test-backup-password"})
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
from csrf_client import TestClient  # noqa: E402

from app.db import SessionLocal, init_database  # noqa: E402
init_database()
from app.main import app  # noqa: E402
from app.models import Accessory, Ammo, AmmoBrand, Firearm  # noqa: E402

WB = os.path.join(ROOT, "app", "assets", "FIT Example Spreadsheet.xlsx")
fails = []


def ok(cond, msg):
    print(("  PASS " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)


c = TestClient(app, base_url="http://testserver")
c.post("/setup", data={"signin_switch": "1", "username": "dave", "password": "correct-horse", "confirm": "correct-horse"})


def upload():
    with open(WB, "rb") as fh:
        r = c.post("/import", files={"workbook": ("FIT Example Spreadsheet.xlsx", fh.read(),
                                                  "application/vnd.ms-excel")}, follow_redirects=False)
    url = r.headers["location"]
    page = c.get(url).text
    form = {}
    for m in re.finditer(r'<select name="(map_\d+)">(.*?)</select>', page, re.S):
        sel = re.search(r'<option value="([^"]*)" selected', m.group(2))
        form[m.group(1)] = sel.group(1) if sel else "__new__"
    return url, page, form


def snapshot():
    with SessionLocal() as db:
        return {f.id: (f.record_number, f.model, f.serial_number) for f in db.query(Firearm)}


# 1. Empty FIT, with only ammo and an accessory: import keeps the spreadsheet's numbers; ammo untouched
with SessionLocal() as db:
    b = AmmoBrand(name="Federal"); db.add(b); db.flush()
    db.add(Ammo(brand_id=b.id, quantity=250, notes="keep me"))
    db.add(Accessory(name="Range bag", quantity=1)); db.commit()
ok("will be <strong>added</strong>" not in c.get("/import").text, "empty FIT: no 'added' notice on the Import page")
url, page, form = upload()
ok("Adding to the" not in page and "Sheet #" not in page and "Import " in page, "empty FIT: preview as before")
r = c.post(url, data=form)
ok("Import complete" in r.text and "added to the firearms already in FIT" not in r.text, "empty FIT: imported")
first = snapshot()
n = len(first)
sheet_numbers = sorted(v[0] for v in first.values())
ok(n >= 2 and sheet_numbers[0] == "001", f"{n} firearms with the spreadsheet's numbers ({sheet_numbers[0]}…)")
with SessionLocal() as db:
    a = db.query(Ammo).one()
    ok((a.quantity, a.notes, a.brand) == (250, "keep me", "Federal"), "ammo not touched by the import")
    ok(db.query(Accessory).filter_by(name="Range bag").count() == 1, "accessory not touched by the import")

# 2. FIT with firearms: add the same spreadsheet again
page = c.get("/import").text
ok(f"FIT already has {n} firearms" in page and "will be" in page and "added</strong>" in page,
   "Import page says the firearms will be added")
url, page, form = upload()
top = max(int(v[0]) for v in first.values())
start, end = str(top + 1).zfill(3), str(top + n).zfill(3)
ok(f"Adding to the {n} firearms already in FIT" in page and f"<strong>{start}</strong> to <strong>{end}</strong>" in page,
   f"preview: new records {start} to {end}")
ok("Sheet #" in page and f"Add {n} firearms" in page and "disabled" not in page.split("toolbar")[-1],
   "preview shows Sheet # and an Add button")
ok("already in FIT:" in page, "preview warns about serial numbers already in FIT")
ok("appears more than once" not in page, "no warnings about the spreadsheet's own record numbers")
r = c.post(url, data=form)
ok("Import complete" in r.text and f"as records <strong>{start}</strong> to <strong>{end}</strong>" in r.text,
   "done page gives the new record numbers")
after = snapshot()
ok(len(after) == 2 * n, f"now {2 * n} firearms")
ok(all(after[k] == v for k, v in first.items()), "the firearms already in FIT are unchanged")
new = sorted(v[0] for k, v in after.items() if k not in first)
ok(new == [str(i).zfill(3) for i in range(top + 1, top + n + 1)], "new firearms got the next free numbers in order")
rn = [v[0] for v in after.values()]
ok(len(rn) == len(set(rn)), "no record number used twice")
with SessionLocal() as db:
    order = [f.model for f in sorted(db.query(Firearm), key=lambda f: int(f.record_number))]
    ok(order[:n] == order[n:], "same spreadsheet order in both imports")
    ok(db.query(Ammo).one().quantity == 250, "ammo still not touched")
log = c.get("/admin/audit").text
ok(f"added to the {n} already in FIT, as records {start}–{end}" in log, "audit log records the add")

# 3. A firearm added between preview and import: numbers are worked out again at Import
url, page, form = upload()
with SessionLocal() as db:
    db.add(Firearm(record_number=str(top + 2 * n + 1).zfill(3), model="Added meanwhile", is_sold=False,
                   cr_eligible=False)); db.commit()
c.post(url, data=form)
rn = [v[0] for v in snapshot().values()]
ok(len(rn) == len(set(rn)) and len(rn) == 3 * n + 1, "renumbered at Import time – still no duplicates")

print("FAILED: " + "; ".join(fails) if fails else "All 4.4.0 checks passed")
sys.exit(1 if fails else 0)

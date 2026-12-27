"""Accessory quantity, separate items, split, location 'same as firearm', A–Z list, report columns.
Run:  python tests/accessory_qty_test.py      (fresh SQLite database in a temp folder)"""
import os
import re
import sys
import tempfile
from decimal import Decimal

tmp = tempfile.mkdtemp(prefix="fit-qty-")
os.environ.update({
    "DATABASE_URL": f"sqlite:///{tmp}/fit.db", "FIT_EDITION": "windows",
    "FIT_SESSION_SECRET": "s" * 40, "FIT_ENCRYPTION_KEY": "k" * 40,
    "FIT_DATA_DIR": f"{tmp}/data", "FIT_BACKUP_DIR": f"{tmp}/bk", "FIT_BACKUPS_ENABLED": "false",
    "FIT_BACKUP_PASSWORD": "backup-pw-123", "FIT_SECURE_COOKIES": "false",
})
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from csrf_client import TestClient  # noqa: E402

from app.db import SessionLocal, init_database  # noqa: E402
init_database()
from app.main import app  # noqa: E402
from app.models import Accessory, Firearm, Location, Manufacturer, Style  # noqa: E402

fails = []


def ok(cond, msg):
    print(("  PASS " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)


def flashes(r):
    return re.findall(r'class="flash[^"]*">(.*?)</div>', r.text, re.S)


with SessionLocal() as db:
    safe, bench = Location(name="Gun Safe"), Location(name="Workbench")
    st, mf = db.query(Style).first() or Style(name="Rifle"), Manufacturer(name="Colt")
    db.add_all([safe, bench, st, mf]); db.flush()
    ar = Firearm(record_number="001", style_id=st.id, manufacturer_id=mf.id, model="AR-15", location_id=safe.id, price_paid=900)
    db.add(ar); db.commit()
    AR, SAFE, BENCH = ar.id, safe.id, bench.id

with TestClient(app) as c:
    c.post("/setup", data={"signin_switch": "1", "require_signin": "on", "username": "dave",
                           "password": "correct-horse", "confirm": "correct-horse"})
    c.post("/login", data={"username": "dave", "password": "correct-horse", "next": "/"})

    # quantity row
    r = c.post("/accessories", data={"name": "PMAG 30", "manufacturer": "Magpul", "quantity": "6", "cost": "15.00",
                                     "location_id": str(BENCH)})
    ok(any("PMAG 30 × 6" in f for f in flashes(r)), "added 6 magazines on one row")
    page = c.get("/accessories").text
    ok("$90.00" in page and "$15.00 each" in page, "row shows $90.00 and $15.00 each")

    # serial + quantity refused
    r = c.post("/accessories", data={"name": "Red dot", "serial_number": "RD-1", "quantity": "3"})
    ok(any("serial number must have a quantity of 1" in f for f in flashes(r)), "serial with quantity 3 refused")
    with SessionLocal() as db:
        ok(db.query(Accessory).filter_by(name="Red dot").count() == 0, "nothing added")

    # separate items
    r = c.post("/accessories", data={"name": "Red dot", "serial_number": "RD-1", "quantity": "3", "separate": "on", "cost": "200"})
    with SessionLocal() as db:
        rd = db.query(Accessory).filter_by(name="Red dot").order_by(Accessory.id).all()
        ok(len(rd) == 3 and all(a.qty == 1 for a in rd), "3 separate rows of quantity 1")
        ok(rd[0].serial_number == "RD-1" and not rd[1].serial_number and not rd[2].serial_number, "serial only on the first")

    # split 4 to the AR, location same as firearm
    with SessionLocal() as db:
        mag = db.query(Accessory).filter_by(name="PMAG 30").one()
    ok(c.get(f"/accessories/{mag.id}/split").status_code == 200, "split page opens")
    r = c.post(f"/accessories/{mag.id}/split", data={"count": "6", "firearm_id": str(AR)})
    ok(any("Move fewer than 6" in f for f in flashes(r)), "can't move all of them")
    r = c.post(f"/accessories/{mag.id}/split", data={"count": "4", "firearm_id": str(AR), "location_id": "", "back": "/accessories"})
    ok(any("Moved 4 × PMAG 30" in f for f in flashes(r)), "split 4 to the AR")
    with SessionLocal() as db:
        mags = db.query(Accessory).filter_by(name="PMAG 30").order_by(Accessory.id).all()
        ok([m.qty for m in mags] == [2, 4], "rows now 2 and 4")
        ok(mags[1].effective_location and mags[1].effective_location.name == "Gun Safe", "split row is in the firearm's location")
        ok(mags[0].effective_location.name == "Workbench", "remaining row keeps its location")
        f = db.get(Firearm, AR)
        ok(f.accessories_cost == Decimal("60.00"), f"AR accessories cost = 4 × $15 ({f.accessories_cost})")
        ok(f.total_cost == Decimal("960.00"), f"AR total cost includes them ({f.total_cost})")

    # location filter uses the firearm's location
    page = c.get(f"/accessories?location={SAFE}").text
    ok(page.count("PMAG 30") >= 1 and f"acc-{mags[1].id}" in page and f"acc-{mags[0].id}\"" not in page,
       "location filter finds the split row by the firearm's location")

    # edit quantity; serial locks
    r = c.post(f"/accessories/{mags[0].id}", data={"name": "PMAG 30", "quantity": "5", "cost": "15", "location_id": str(BENCH)})
    with SessionLocal() as db:
        ok(db.get(Accessory, mags[0].id).qty == 5, "quantity edited to 5")
    r = c.post(f"/accessories/{mags[0].id}", data={"name": "PMAG 30", "quantity": "5", "serial_number": "X1"})
    with SessionLocal() as db:
        a0 = db.get(Accessory, mags[0].id)
        ok(a0.qty == 5 and not a0.serial_number, "edit with serial + quantity 5 refused, nothing changed")

    # list A–Z
    page = c.get("/accessories").text
    names = re.findall(r'<tr id="(?:acc|m)-[^"]+">\s*<td><strong>([^<]+)</strong>', page)
    ok(names == sorted(names, key=str.lower), f"list in A–Z order {names}")
    ok("Split</a>" in page, "Split button shown for quantity rows")

    # search box
    page = c.get("/accessories", params={"q": "pmag gun safe"}).text
    ok(f'acc-{mags[1].id}"' in page and f'acc-{mags[0].id}"' not in page, "search: every word must match (name + location)")
    page = c.get("/accessories", params={"q": "rd1"}).text
    ok(page.count('<td><strong>Red dot</strong>') == 1, "search finds a serial number without its dash")
    ok("Nothing matches" in c.get("/accessories", params={"q": "zzzq"}).text, "search with no results")

    # printing / saving what's shown
    page = c.get("/accessories", params={"q": "pmag", "location": str(SAFE)}).text
    m_ = re.search(r'data-url="(/reports/print/accessories\?[^"]+)"', page)
    ok(m_ is not None and "q=pmag" in m_.group(1), "Print button carries the filters")
    rep = c.get(m_.group(1).replace("&amp;", "&")).text
    ok(rep.count("PMAG 30") == 1 and "Red dot" not in rep and "Gun Safe" in rep, "printout has only the filtered rows")
    ok("search “pmag”" in rep, "printout says what it was filtered by")
    pdf_ = c.get("/reports/accessories.pdf", params={"q": "red dot"})
    ok(pdf_.status_code == 200 and pdf_.content[:5] == b"%PDF-", "filtered PDF")
    allrep = c.get("/reports/print/accessories", params={"category": "__all__"}).text
    ok("Red dot" in allrep and "PMAG 30" in allrep, "Reports page (category only) still prints everything")

    # report columns
    rep = c.get("/reports/print/accessories?category=__all__").text
    ok(">Qty<" in rep and ">Notes<" in rep, "accessories report has Qty and Notes columns")
    c.post(f"/accessories/{mags[1].id}", data={"name": "PMAG 30", "quantity": "4", "cost": "15", "firearm_id": str(AR),
                                               "notes": "Gen M3 black"})
    rep = c.get("/reports/print/accessories?category=__all__").text
    ok("Gen M3 black" in rep and "$60.00" in rep and "$15.00 each" in rep, "report shows notes and quantity × cost")
    ok(c.get("/firearms/%d" % AR).text.count("4 × $15.00") == 1, "firearm page shows 4 × $15.00")
    x = c.get("/export/fit-export.xlsx")
    import io
    import openpyxl
    ws = openpyxl.load_workbook(io.BytesIO(x.content))["Accessories"]
    head = [c_.value for c_ in ws[1]]
    ok(x.status_code == 200 and "Quantity" in head and "Total Cost" in head, f"Excel export has Quantity and Total Cost {head}")

print("\nRESULT:", "FAILED – " + "; ".join(fails) if fails else "PASSED")
sys.exit(1 if fails else 0)

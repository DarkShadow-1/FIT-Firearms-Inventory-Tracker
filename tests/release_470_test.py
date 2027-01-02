"""4.7: the dashboard's cost panel adds Unlinked accessories (in its Total), and report 16 – Total Valuation
Report – shows the same categories with item counts and the total (Print and PDF).
Run:  python tests/release_470_test.py        (fresh SQLite database)"""
import os
import re
import sys
import tempfile
from decimal import Decimal as M

tmp = tempfile.mkdtemp(prefix="fit-470-")
os.environ.update({"DATABASE_URL": f"sqlite:///{tmp}/fit.db", "FIT_EDITION": "docker",
                   "FIT_SESSION_SECRET": "s" * 40, "FIT_ENCRYPTION_KEY": "k" * 40,
                   "FIT_DATA_DIR": f"{tmp}/data", "FIT_BACKUP_DIR": f"{tmp}/bk", "FIT_BACKUPS_ENABLED": "false",
                   "FIT_SECURE_COOKIES": "false", "FIT_UPDATE_CHECK": "0", "FIT_BACKUP_PASSWORD": "test-backup-password"})
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from csrf_client import TestClient  # noqa: E402

from app.db import SessionLocal, init_database  # noqa: E402
init_database()
from app.main import app  # noqa: E402
from app.models import Accessory, Firearm, WorkRecord  # noqa: E402
from app.services import inventory  # noqa: E402

fails = []


def ok(cond, msg):
    print(("  PASS " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)


c = TestClient(app, base_url="http://testserver")
c.post("/setup", data={"signin_switch": "1", "username": "dave", "password": "correct-horse", "confirm": "correct-horse"})

with SessionLocal() as db:               # empty FIT: all $0.00
    v = inventory.valuation(db)
    ok([r["label"] for r in v["rows"]] == ["Firearms", "Sights / scopes", "Lights / lasers", "Linked accessories",
                                           "Unlinked accessories", "Work performed"] and v["total"] == 0,
       "empty: six categories, total $0.00")
page = c.get("/reports").text
ok('id="r16"' in page and '<span class="num">16</span>Total Valuation Report</h3>' in page, "report 16 on the Reports page")
ok(c.get("/reports/valuation.pdf").content[:4] == b"%PDF", "empty: PDF still made")

with SessionLocal() as db:
    f1 = Firearm(record_number="001", model="A", price_paid=M("500.00"), optic_name="Dot", optic_cost=M("300.00"),
                 light_name="Light", light_cost=M("150.00"), is_sold=False, cr_eligible=False)
    f2 = Firearm(record_number="002", model="B", price_paid=M("1000.00"), optic_name="Scope (no price)",
                 is_sold=False, cr_eligible=False)
    f3 = Firearm(record_number="003", model="Sold", price_paid=M("700.00"), optic_cost=M("99.00"), is_sold=True,
                 cr_eligible=False)
    db.add_all([f1, f2, f3]); db.flush()
    db.add_all([Accessory(name="Mag", cost=M("25.00"), quantity=4, firearm_id=f1.id),
                Accessory(name="On sold", cost=M("60.00"), quantity=1, firearm_id=f3.id),
                Accessory(name="PMAG", cost=M("15.00"), quantity=10),
                Accessory(name="Bag", cost=None, quantity=1),
                WorkRecord(firearm_id=f1.id, work="Milling", cost=M("120.00")),
                WorkRecord(firearm_id=f3.id, work="On sold", cost=M("80.00"))])
    db.commit()
    v = inventory.valuation(db)
rows = {r["label"]: (r["count"], r["cost"]) for r in v["rows"]}
ok(rows["Firearms"] == (2, M("1500.00")), f"firearms: active only {rows['Firearms']}")
ok(rows["Sights / scopes"] == (2, M("300.00")), "sights: both counted, the one without a price as $0")
ok(rows["Lights / lasers"] == (1, M("150.00")), "lights")
ok(rows["Linked accessories"] == (4, M("100.00")), "linked accessories: quantity × price, not the sold firearm's")
ok(rows["Unlinked accessories"] == (11, M("150.00")), "unlinked accessories: quantity × price, no price = $0")
ok(rows["Work performed"] == (1, M("120.00")), "work: active firearms only")
ok(v["total"] == M("2320.00"), f"total {v['total']}")

dash = c.get("/").text
panel = dash.split("Cost of active firearms")[1].split("</table>")[0]
ok("<td>Unlinked accessories</td><td class=\"num\">$150.00</td>" in panel, "dashboard: Unlinked accessories line")
ok("$2,320.00" in panel, "dashboard: Total includes them")
ok('href="/reports#r16"' in dash, "dashboard links to report 16")

h = c.get("/reports/print/valuation").text
ok("<h1>Total Valuation Report</h1>" in h and "2 active firearms" in h, "report: heading")
got = re.findall(r"<tr><td>([^<]+)</td><td class=\"num\">([\d,]+)</td><td class=\"num\">\$([\d,.]+)</td></tr>", h)
ok(got == [("Firearms", "2", "1,500.00"), ("Sights / scopes", "2", "300.00"), ("Lights / lasers", "1", "150.00"),
           ("Linked accessories", "4", "100.00"), ("Unlinked accessories", "11", "150.00"), ("Work performed", "1", "120.00")],
   f"report: rows {got}")
ok(re.search(r'class="total"><td>Total</td><td></td><td class="num">\$2,320.00', h), "report: total matches the dashboard")
r = c.get("/reports/valuation.pdf?dl=1")
ok(r.content[:4] == b"%PDF" and "Total%20Valuation%20Report.pdf" in r.headers["content-disposition"], "report: PDF")

print("FAILED: " + "; ".join(fails) if fails else "All 4.7.0 checks passed")
sys.exit(1 if fails else 0)

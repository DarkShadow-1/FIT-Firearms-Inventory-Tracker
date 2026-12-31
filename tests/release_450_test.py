"""4.5: reports 13 (Ammo List), 14 (Ammo List – one caliber / gauge) and 15 (Ammo Summary): Print pages and
PDFs, grouping and totals, the caliber drop-down, file names.
Run:  python tests/release_450_test.py        (fresh SQLite database)"""
import os
import re
import sys
import tempfile

tmp = tempfile.mkdtemp(prefix="fit-450-")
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
page = c.get("/reports").text
for n, t in ((13, "Ammo List"), (14, "Ammo List – Specific Caliber / Gauge"), (15, "Ammo Summary")):
    ok(f'<span class="num">{n}</span>{t}</h3>' in page, f"report {n}: {t}")
ok(page.count('data-url="/reports/ammo.pdf" data-filename="Ammo List.pdf" disabled') == 1
   and 'data-url="/reports/ammo-summary.pdf" data-filename="Ammo Summary.pdf" disabled' in page,
   "no ammo yet: 13 and 15 buttons are off")

with SessionLocal() as db:
    n9, n12 = Caliber(name="9mm", sort_order=1), Caliber(name="12 Gauge", sort_order=2)
    fed, win = AmmoBrand(name="Federal"), AmmoBrand(name="Winchester")
    fmj, buck = AmmoLoad(name="124gr FMJ"), AmmoLoad(name="00 Buck")
    safe = Location(name="Safe")
    db.add_all([n9, n12, fed, win, fmj, buck, safe]); db.flush()
    db.add_all([Ammo(caliber_id=n9.id, brand_id=win.id, load_id=fmj.id, quantity=250, location_id=safe.id),
                Ammo(caliber_id=n9.id, brand_id=fed.id, load_id=fmj.id, quantity=1500, notes="range"),
                Ammo(caliber_id=n12.id, brand_id=fed.id, load_id=buck.id, quantity=25),
                Ammo(quantity=40, notes="mixed")])
    db.commit()
    c9, c12 = n9.id, n12.id

page = c.get("/reports").text
pick = page.split('id="pick14"')[1].split("</select>")[0]
ok(f'value="{c9}" data-filename="Ammo List - 9mm.pdf">9mm (1,750 rounds)' in pick
   and f'value="{c12}"' in pick and 'value="none"' in pick, "report 14: caliber drop-down with round counts")
ok(pick.index("9mm") < pick.index("12 Gauge") < pick.index("(no caliber"), "… in the Calibers list's order, blank last")

h = c.get("/reports/print/ammo").text
ok("<h1>Ammo List</h1>" in h and "4 entries · 1,815 rounds · 3 calibers / gauges" in h, "13: heading and counts")
ok(h.index("Federal") < h.index("Winchester") < h.index("12 Gauge</td></tr>"), "13: grouped by caliber, brand A–Z")
ok("9mm subtotal" in h and "1,750" in h and "12 Gauge subtotal" in h and "(no caliber / gauge) subtotal" in h,
   "13: subtotals")
ok(re.search(r'class="total"><td colspan="3">Total</td><td class="num">1,815', h), "13: total")
r = c.get("/reports/ammo.pdf?dl=1")
ok(r.content[:4] == b"%PDF" and "Ammo%20List.pdf" in r.headers["content-disposition"], "13: PDF")

h = c.get(f"/reports/print/ammo?caliber={c9}").text
ok("<h1>Ammo List – 9mm</h1>" in h and "2 entries · 1,750 rounds" in h and "12 Gauge" not in h
   and "subtotal" not in h, "14: one caliber, same layout, no subtotal rows")
r = c.get(f"/reports/ammo.pdf?caliber={c9}&dl=1")
ok(r.content[:4] == b"%PDF" and "Ammo%20List%20-%209mm.pdf" in r.headers["content-disposition"], "14: PDF named for it")
ok("mixed" in c.get("/reports/print/ammo?caliber=none").text, "14: (no caliber / gauge)")
ok(c.get("/reports/ammo.pdf?caliber=99999").status_code == 404 and c.get("/reports/ammo.pdf?caliber=x").status_code == 404,
   "14: unknown caliber → not found")

h = c.get("/reports/print/ammo-summary").text
ok("<h1>Ammo Summary</h1>" in h and "3 calibers / gauges · 1,815 rounds" in h, "15: heading")
rows = re.findall(r"<tr><td>([^<]+)</td><td class=\"num\">([\d,]+)</td></tr>", h)
ok(rows == [("9mm", "1,750"), ("12 Gauge", "25"), ("(no caliber / gauge)", "40")], f"15: one line per caliber {rows}")
ok(re.search(r'class="total"><td>Total</td><td class="num">1,815', h), "15: grand total")
r = c.get("/reports/ammo-summary.pdf?dl=1")
ok(r.content[:4] == b"%PDF" and "Ammo%20Summary.pdf" in r.headers["content-disposition"], "15: PDF")

print("FAILED: " + "; ".join(fails) if fails else "All 4.5.0 checks passed")
sys.exit(1 if fails else 0)

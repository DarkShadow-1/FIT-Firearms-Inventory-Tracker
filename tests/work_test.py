"""Work performed: form rows, totals, firearm page, datasheet, dashboard, exports, transfer table.
Run:  python tests/work_test.py      (fresh SQLite database in a temp folder)"""
import csv
import io
import os
import re
import sys
import tempfile
from decimal import Decimal

tmp = tempfile.mkdtemp(prefix="fit-work-")
os.environ.update({
    "DATABASE_URL": f"sqlite:///{tmp}/fit.db", "FIT_EDITION": "windows",
    "FIT_SESSION_SECRET": "s" * 40, "FIT_ENCRYPTION_KEY": "k" * 40,
    "FIT_DATA_DIR": f"{tmp}/data", "FIT_BACKUP_DIR": f"{tmp}/bk", "FIT_BACKUPS_ENABLED": "false",
    "FIT_BACKUP_PASSWORD": "backup-pw-123", "FIT_SECURE_COOKIES": "false",
    "FIT_PDF_ENGINE": "chromium",   # the desktop apps' PDF engine (Edge/Chrome)
})
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
import openpyxl  # noqa: E402
from csrf_client import TestClient  # noqa: E402

from app.db import SessionLocal, init_database  # noqa: E402
init_database()
from app.main import app  # noqa: E402
from app.models import Firearm, Manufacturer, Style, WorkRecord  # noqa: E402

fails = []


def ok(cond, msg):
    print(("  PASS " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)


with SessionLocal() as db:
    st = db.query(Style).first() or Style(name="Pistol")
    mf = Manufacturer(name="Glock")
    db.add_all([st, mf]); db.commit()
    ST, MF = st.id, mf.id

base = {"style_id": str(ST), "manufacturer_id": str(MF), "model": "G19", "price_paid": "500",
        "optic_cost": "300", "work_form": "1"}


def jobs(*rows):
    out = {k: [] for k in ("work_id", "work_company", "work_desc", "work_date", "work_cost")}
    for r in rows:
        for k, v in zip(out, r):
            out[k].append(v)
    return out


with TestClient(app) as c:
    c.post("/setup", data={"signin_switch": "1", "require_signin": "on", "username": "dave",
                           "password": "correct-horse", "confirm": "correct-horse"})
    c.post("/login", data={"username": "dave", "password": "correct-horse", "next": "/"})
    ok("Work performed" in c.get("/firearms/new").text, "new firearm form has Work performed")

    r = c.post("/firearms/new", data={**base, **jobs(("", "Battle Arms", "Slide milled for RMR", "2026-03-04", "250.00"),
                                                 ("", "Cerakote Pros", "Cerakote FDE", "2026-05-01", "175"),
                                                 ("", "", "", "", ""))})
    fid = int(re.search(r"/firearms/(\d+)", str(r.url)).group(1))
    with SessionLocal() as db:
        f = db.get(Firearm, fid)
        ok(len(f.work_records) == 2, "2 jobs saved, blank row ignored")
        ok(f.work_cost == Decimal("425.00"), f"work cost $425 ({f.work_cost})")
        ok(f.total_cost == Decimal("1225.00"), f"total = 500 + 300 + 425 ({f.total_cost})")
        ids = [w.id for w in f.work_records]

    page = c.get(f"/firearms/{fid}").text
    ok("Slide milled for RMR" in page and "Battle Arms" in page and "$425.00" in page and "$1,225.00" in page,
       "firearm page shows the jobs and totals")
    edit = c.get(f"/firearms/{fid}/edit").text
    ok(edit.count('name="work_company"') == 3 and "Cerakote FDE" in edit, "edit form shows 2 jobs + a blank row")

    # bad cost -> error, nothing changed
    r = c.post(f"/firearms/{fid}/edit", data={**base, **jobs((str(ids[0]), "Battle Arms", "x", "2026-03-04", "abc"))})
    ok("Work performed, row 1" in r.text, "bad cost reported with the row number")
    with SessionLocal() as db:
        ok(len(db.get(Firearm, fid).work_records) == 2, "nothing changed after the error")

    # edit one, remove the other, add one
    c.post(f"/firearms/{fid}/edit", data={**base, **jobs((str(ids[0]), "Battle Arms", "Slide milled + cover plate", "2026-03-04", "275"),
                                                    ("", "Trigger Shop", "Trigger job", "", "120"))})
    with SessionLocal() as db:
        f = db.get(Firearm, fid)
        ok(sorted(w.work for w in f.work_records) == ["Slide milled + cover plate", "Trigger job"], "edited, removed, added")
        ok(f.work_cost == Decimal("395.00") and db.query(WorkRecord).count() == 2, f"work cost now $395 ({f.work_cost})")

    # a form without the section leaves jobs alone
    c.post(f"/firearms/{fid}/edit", data={k: v for k, v in base.items() if k != "work_form"})
    with SessionLocal() as db:
        ok(len(db.get(Firearm, fid).work_records) == 2, "form without the section keeps the jobs")

    # datasheet (with and without prices)
    ds = c.get(f"/reports/print/datasheet/{fid}").text
    ok("Work Performed:" in ds and "Trigger job" in ds and "$395.00" in ds, "datasheet shows work performed and its cost")
    ds_np = c.get(f"/reports/print/datasheet/{fid}?np=1").text
    ok("Trigger job" in ds_np and "$120.00" not in ds_np, "no-price datasheet hides the job costs")
    pdf = c.get(f"/reports/datasheet/{fid}.pdf")
    ok(pdf.status_code == 200 and pdf.content[:5] == b"%PDF-", "datasheet PDF")
    pages = len(re.findall(rb"/Type\s*/Page[^s]", pdf.content))
    ok(pages == 1, f"datasheet is still one page ({pages})")

    # dashboard
    d = c.get("/").text
    ok("Work performed" in d and "$395.00" in d, "dashboard shows work performed cost")

    # exports
    rows = list(csv.reader(io.StringIO(c.get("/export/firearms.csv").content.decode("utf-8-sig"))))
    head = rows[0]
    need = ["Work Performed", "Work Performed Cost", "Sight/Scope Name", "Sight/Scope Category", "Sight/Scope Location",
            "Sight/Scope Notes", "Light/Laser Name", "Light/Laser Category", "Light/Laser Location", "Light/Laser Notes"]
    ok(all(h in head for h in need), f"CSV has the new columns {[h for h in need if h not in head]}")
    row = dict(zip(head, rows[1]))
    ok("Trigger Shop – Trigger job – $120.00" in row["Work Performed"] and row["Work Performed Cost"] == "395.00", "CSV values")
    wb = openpyxl.load_workbook(io.BytesIO(c.get("/export/fit-export.xlsx").content))
    ok("Work Performed" in wb.sheetnames, f"Excel has a Work Performed sheet {wb.sheetnames}")
    ws = wb["Work Performed"]
    ok(ws.max_row == 3 and [x.value for x in ws[1]] == ["Record Number", "Firearm", "Date", "Company", "Work Performed", "Cost"],
       "Work Performed sheet rows")
    fh = [x.value for x in wb["Firearms"][1]]
    ok(all(h in fh for h in need), "Excel Firearms sheet has the new columns")

    # transfer carries the jobs
    from app.services import transfer
    ok("work_records" in [t.name for t in transfer._tables()], "Transfer includes work performed")

    # deleting the firearm removes its jobs
    with SessionLocal() as db:
        db.delete(db.get(Firearm, fid)); db.commit()
        ok(db.query(WorkRecord).count() == 0, "jobs deleted with the firearm")

print("\nRESULT:", "FAILED – " + "; ".join(fails) if fails else "PASSED")
sys.exit(1 if fails else 0)

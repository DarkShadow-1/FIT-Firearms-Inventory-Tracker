"""3.1: the dashboard's type boxes (PCCs, Pistols, Revolvers, Rifles, Shotguns…) open the firearms
list filtered to that type; Total firearms opens the whole active list.
Run:  python tests/release_310_test.py        (fresh SQLite database)"""
import os
import re
import sys
import tempfile

tmp = tempfile.mkdtemp(prefix="fit-310-")
os.environ.update({"DATABASE_URL": f"sqlite:///{tmp}/fit.db", "FIT_EDITION": "docker",
                   "FIT_SESSION_SECRET": "s" * 40, "FIT_ENCRYPTION_KEY": "k" * 40,
                   "FIT_DATA_DIR": f"{tmp}/data", "FIT_BACKUP_DIR": f"{tmp}/bk", "FIT_BACKUPS_ENABLED": "false",
                   "FIT_SECURE_COOKIES": "false"})
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from csrf_client import TestClient  # noqa: E402

from app.db import SessionLocal, init_database  # noqa: E402
init_database()
from app.main import app  # noqa: E402
from app.models import Firearm, Style  # noqa: E402

fails = []


def ok(cond, msg):
    print(("  PASS " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)


c = TestClient(app, base_url="http://testserver")
c.post("/setup", data={"signin_switch": "1", "username": "dave", "password": "correct-horse", "confirm": "correct-horse"})
with SessionLocal() as db:
    styles = {}
    for name in ("Pistol", "Rifle", "Shotgun"):
        st = db.query(Style).filter_by(name=name).one_or_none() or Style(name=name)
        db.add(st)
        db.flush()
        styles[name] = st.id
    rows = [("T-1", "Glock G19", "Pistol"), ("T-2", "Sig P365", "Pistol"), ("T-3", "Ruger 10/22", "Rifle"),
            ("T-4", "Mossberg 500", "Shotgun"), ("T-5", "Mystery Gun", None)]
    for rec, model, st in rows:
        db.add(Firearm(record_number=rec, model=model, style_id=styles.get(st)))
    db.add(Firearm(record_number="T-6", model="Sold Rifle", style_id=styles["Rifle"], is_sold=True))
    db.commit()

dash = c.get("/").text
links = dict((label, href) for href, label in
             re.findall(r'<a class="panel stat stat-link" href="([^"]+)"[^>]*><div class="n">\d+</div><div class="l">([^<]+)</div></a>', dash))
ok(links.get("Total firearms") == "/firearms", f"Total firearms is a link to the full list ({links.get('Total firearms')})")
ok(links.get("Pistols") == f"/firearms?style={styles['Pistol']}", "Pistols box links to the list filtered to pistols")
ok("Rifle" in links and "Shotgun" in links, f"Rifle and Shotgun boxes are links ({sorted(links)})")
ok(links.get("(no style)") == "/firearms?style=-1", "(no style) box links too")


def models(href):
    page = c.get(href).text
    return sorted(m for _, m, _ in rows if m in page) + (["Sold Rifle"] if "Sold Rifle" in page else [])


ok(models(links["Pistols"]) == ["Glock G19", "Sig P365"], f"Pistols shows only the 2 pistols ({models(links['Pistols'])})")
ok(models(links["Rifle"]) == ["Ruger 10/22"], "Rifle shows the active rifle, not the sold one")
ok(models(links["Shotgun"]) == ["Mossberg 500"], "Shotgun shows only the shotgun")
ok(models(links["(no style)"]) == ["Mystery Gun"], "(no style) shows the firearm without a style")
ok(len(models(links["Total firearms"])) == 5, "Total firearms shows all 5 active firearms")
page = c.get(links["Pistols"]).text
ok(f'<option value="{styles["Pistol"]}" selected>Pistol</option>' in page, "the list's Style filter shows Pistol, so it can be changed or cleared")
ok('<option value="-1" selected>(no style)</option>' in c.get("/firearms?style=-1").text, "… and (no style) for that box")
css = c.get("/static/fit.css").text
ok("a.stat-link:hover" in css, "the boxes highlight under the mouse")

print("\nALL PASSED" if not fails else f"\n{len(fails)} FAILED")
sys.exit(1 if fails else 0)

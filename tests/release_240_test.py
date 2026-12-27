"""2.4: CSRF tokens, session length and Sign out everywhere, bulk edit, Duplicate firearm.
Run:  python tests/release_240_test.py      (fresh SQLite database, Docker edition)
Uses the plain test client, so form tokens are tested exactly as a browser sends them."""
import io
import os
import re
import sys
import tempfile
import time

tmp = tempfile.mkdtemp(prefix="fit-240-")
os.environ.update({
    "DATABASE_URL": f"sqlite:///{tmp}/fit.db", "FIT_EDITION": "docker",
    "FIT_SESSION_SECRET": "s" * 40, "FIT_ENCRYPTION_KEY": "k" * 40,
    "FIT_DATA_DIR": f"{tmp}/data", "FIT_BACKUP_DIR": f"{tmp}/bk", "FIT_BACKUPS_ENABLED": "false",
    "FIT_SECURE_COOKIES": "false",
})
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from fastapi.testclient import TestClient  # noqa: E402  (the plain client: no automatic token)
from PIL import Image  # noqa: E402

from app.db import SessionLocal, init_database  # noqa: E402
init_database()
from app import auth  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (Accessory, AccessoryCategory, AuditLog, Caliber, Firearm, Location,  # noqa: E402
                        Manufacturer, Style)

fails = []


def ok(cond, msg):
    print(("  PASS " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)


def form_token(html):
    m = re.search(r'<form\b[^>]*method="post"[^>]*><input type="hidden" name="csrf_token" value="([^"]+)">', html)
    return m.group(1) if m else None


def flashes(r):
    return [re.sub(r"<[^>]+>", "", x).strip() for x in re.findall(r'class="flash[^"]*">(.*?)</div>', r.text, re.S)]


PW = "correct-horse-battery"
c = TestClient(app, client=("10.0.0.5", 1))

print("CSRF tokens")
r = c.get("/setup")
tok = form_token(r.text)
ok(tok and c.cookies.get("fit_csrf") == tok, "the page's form has the token as its first field, and the fit_csrf cookie matches")
r = c.post("/setup", data={"username": "dave", "password": PW, "confirm": PW, "signin_switch": "1",
                           "require_signin": "on"}, follow_redirects=False)
ok(r.status_code == 303 and r.headers["location"] == "/setup", "a post without a token isn't accepted (back to the page)")
r = c.post("/setup", data={"csrf_token": tok, "username": "dave", "password": PW, "confirm": PW,
                           "signin_switch": "1", "require_signin": "on"}, follow_redirects=False)
ok(r.status_code == 303 and r.headers["location"] != "/setup", "with the token it works")
r = c.get("/login")
c.post("/login", data={"csrf_token": form_token(r.text), "username": "dave", "password": PW, "next": "/"})
page = c.get("/admin").text
tok = form_token(page)
n_forms = len(re.findall(r'<form\b[^>]*method="post"', page))
n_tok = page.count('name="csrf_token"')
ok(n_forms > 10 and n_forms == n_tok, f"every post form on Admin has the token ({n_tok}/{n_forms})")
ok(c.get("/").status_code == 200, "signed in")
r = c.post("/admin/settings/display", data={"hide_ammo": "on"}, follow_redirects=False)
ok(r.status_code == 403 and "This page has expired" in r.text, "signed in: a post without a token is refused (403)")
r = c.post("/admin/settings/display", data={"csrf_token": "forged", "hide_ammo": "on"}, follow_redirects=False)
ok(r.status_code == 403, "a wrong token is refused")
with SessionLocal() as db:
    ok(db.query(AuditLog).filter_by(action="csrf").count() == 2, "refusals are in the audit log")
r = c.post("/admin/settings/display", data={"csrf_token": tok, "hide_ammo": "on"}, follow_redirects=False)
ok(r.status_code == 303, "the form token works")
r = c.post("/admin/settings/display", data={}, headers={"X-CSRF-Token": c.cookies.get("fit_csrf")},
           follow_redirects=False)
ok(r.status_code == 303, "the X-CSRF-Token header (fit.js) works")
other = TestClient(app, client=("10.0.0.6", 1))
other.get("/login")
r = other.post("/admin/settings/display", data={"csrf_token": tok}, follow_redirects=False)
ok(r.status_code in (303, 403) and "/admin" not in r.headers.get("location", ""),
   "another browser can't use this session's token")

with SessionLocal() as db:
    st, mf, cal = Style(name="Pistol"), Manufacturer(name="Glock"), Caliber(name="9mm")
    safe, closet, vault = Location(name="Gun Safe"), Location(name="Closet"), Location(name="Vault")
    db.add_all([st, mf, cal, safe, closet, vault]); db.flush()
    ids = []
    for i in range(3):
        f = Firearm(record_number=f"R-{i + 1}", style_id=st.id, manufacturer_id=mf.id, caliber_id=cal.id,
                    model=f"G{19 + i}", serial_number=f"SN{i}", location_id=safe.id, price_paid=500,
                    notes="first note" if i == 0 else None)
        db.add(f); db.flush(); ids.append(f.id)
    cat_m, cat_s = AccessoryCategory(name="Magazine"), AccessoryCategory(name="Sling")
    db.add_all([cat_m, cat_s]); db.flush()
    acc = [Accessory(name=f"Mag {i}", category_id=cat_m.id, quantity=1, location_id=safe.id) for i in range(2)]
    db.add_all(acc); db.commit()
    acc_ids = [a.id for a in acc]
    loc = {"safe": safe.id, "closet": closet.id, "vault": vault.id}
    cats = {"m": cat_m.id, "s": cat_s.id}

# multipart upload: the token is the first part; a large photo still streams through
img = Image.effect_noise((2400, 1800), 80).convert("RGB"); b = io.BytesIO(); img.save(b, "JPEG", quality=95)
big = b.getvalue()
page = c.get(f"/firearms/{ids[0]}").text
ftok = form_token(page)
r = c.post(f"/firearms/{ids[0]}/photos", files={"photos": ("p.jpg", big, "image/jpeg")}, follow_redirects=False)
ok(r.status_code == 403, "an upload without a token is refused")
r = c.post(f"/firearms/{ids[0]}/photos", data={"csrf_token": ftok}, files={"photos": ("p.jpg", big, "image/jpeg")},
           follow_redirects=False)
with SessionLocal() as db:
    nph = len(db.get(Firearm, ids[0]).photos)
ok(r.status_code == 303 and nph == 1, f"an upload with the token works ({len(big) // 1024} KB photo saved)")

print("Bulk edit")
lst = c.get("/firearms").text
ok('id="bulk-form"' in lst and lst.count('data-select="firearms"') == 3, "Firearms list has tick boxes and Edit selected")
r = c.get(f"/bulk/firearms?ids={ids[0]}&ids={ids[1]}&back=/firearms")
ok(r.status_code == 200 and "Edit 2 firearms at once" in r.text and "R-1" in r.text and "R-3" not in r.text,
   "the bulk page lists the 2 chosen firearms")
r = c.post("/bulk/firearms", data={"csrf_token": form_token(r.text), "back": "/firearms",
                                   "ids": [str(ids[0]), str(ids[1])], "location_id": str(loc["closet"]),
                                   "style_id": "", "caliber_id": "", "finish_id": "", "action_id": "",
                                   "grip_material_id": "", "condition_grade_mode": "set", "condition_grade": "Excellent",
                                   "cr_eligible": "yes", "add_note": "Moved for cleaning"}, follow_redirects=True)
with SessionLocal() as db:
    fs = [db.get(Firearm, i) for i in ids]
    ok(fs[0].location_id == fs[1].location_id == loc["closet"] and fs[2].location_id == loc["safe"],
       "location changed on the 2 chosen, not the third")
    ok(fs[0].condition_grade == "Excellent" and fs[0].cr_eligible and not fs[2].cr_eligible, "condition and C&R set")
    ok(fs[0].notes == "first note\nMoved for cleaning" and fs[1].notes == "Moved for cleaning",
       "note added on a new line, existing notes kept")
    ok(fs[0].style_id == fs[1].style_id and fs[0].caliber_id, "fields left as they were stay")
    ok(db.query(AuditLog).filter_by(action="bulk-edit").count() == 1
       and db.query(AuditLog).filter(AuditLog.action == "update", AuditLog.table_name == "firearms").count() >= 2,
       "audit log: one bulk entry plus each firearm's change")
ok(any("Changed" in f and "2 firearms" in f for f in flashes(r)), "says what was changed")
r = c.get(f"/bulk/firearms?ids={ids[2]}")
c.post("/bulk/firearms", data={"csrf_token": form_token(r.text), "ids": [str(ids[2])], "location_id": "__none__"})
with SessionLocal() as db:
    ok(db.get(Firearm, ids[2]).location_id is None, "(none) clears a field")
r = c.get(f"/bulk/accessories?ids={acc_ids[0]}&ids={acc_ids[1]}&back=/accessories")
c.post("/bulk/accessories", data={"csrf_token": form_token(r.text), "ids": [str(x) for x in acc_ids],
                                  "location_id": str(loc["vault"]), "category_id": str(cats["s"])})
with SessionLocal() as db:
    a = [db.get(Accessory, x) for x in acc_ids]
    ok(all(x.location_id == loc["vault"] and x.category_id == cats["s"] for x in a), "accessories: location and category")
ok('data-select="accessories"' in c.get("/accessories").text, "Accessories list has tick boxes")
r = c.get("/bulk/firearms?back=/firearms", follow_redirects=True)
ok(any("Tick the items" in f for f in flashes(r)), "nothing ticked: asks to tick first")

print("Duplicate a firearm")
ok(f'href="/firearms/{ids[0]}/duplicate"' in c.get(f"/firearms/{ids[0]}").text, "firearm page has Duplicate")
r = c.get(f"/firearms/{ids[0]}/duplicate")
ok(r.status_code == 200 and "A copy of" in r.text and 'value="G19"' in r.text and "SN0" not in r.text,
   "the copy has the model but not the serial number")
with SessionLocal() as db:
    ok(db.query(Firearm).count() == 3, "nothing is created until Save")
html = r.text
rec = re.search(r'name="record_number" value="([^"]+)"', html)
fields = {"csrf_token": form_token(html), "record_number": rec.group(1) if rec else "R-4", "model": "G19",
          "style_id": str(fs[0].style_id), "manufacturer_id": str(fs[0].manufacturer_id),
          "caliber_id": str(fs[0].caliber_id), "location_id": str(loc["closet"]), "serial_number": "NEW123"}
r = c.post("/firearms/new", data=fields, follow_redirects=False)
with SessionLocal() as db:
    new = db.query(Firearm).filter_by(serial_number=None).first() or db.query(Firearm).order_by(Firearm.id.desc()).first()
    ok(r.status_code == 303 and db.query(Firearm).count() == 4 and new.model == "G19" and new.price_paid is None,
       "saving the copy creates a new firearm (purchase details not copied)")

print("Session length and Sign out everywhere")
r = c.get("/admin")
ok('name="session_hours"' in r.text and "Sign out everywhere" in r.text, "Admin → Sessions has both")
c.post("/admin/settings/idle", data={"csrf_token": form_token(r.text), "idle_minutes": "0"})   # idle sign-out off
c.post("/admin/settings/session", data={"csrf_token": form_token(c.get("/admin").text), "session_hours": "2"})
real = time.time
auth.time.time = lambda: real() + 2 * 3600 + 60
r = c.get("/", follow_redirects=False)
auth.time.time = real
ok(r.status_code == 303 and "expired=5" in r.headers["location"], "a sign-in ends after the chosen time (2 hours)")
d1, d2 = TestClient(app, client=("10.0.1.1", 1)), TestClient(app, client=("10.0.1.2", 1))
for d in (d1, d2):
    d.post("/login", data={"csrf_token": form_token(d.get("/login").text), "username": "dave", "password": PW, "next": "/"})
ok(d1.get("/", follow_redirects=False).status_code == 200 and d2.get("/", follow_redirects=False).status_code == 200,
   "two devices signed in")
r = d1.post("/admin/settings/signout-all", data={"csrf_token": form_token(d1.get("/admin").text)}, follow_redirects=False)
ok("expired=4" in r.headers.get("location", ""), "Sign out everywhere signs out this device")
r = d2.get("/", follow_redirects=False)
ok(r.status_code == 303 and "expired=4" in r.headers["location"], "… and the other one")
ok("signed out on every device" in TestClient(app).get("/login?expired=4").text, "the sign-in page says why")
d3 = TestClient(app, client=("10.0.1.3", 1))
d3.post("/login", data={"csrf_token": form_token(d3.get("/login").text), "username": "dave", "password": PW, "next": "/"})
ok(d3.get("/", follow_redirects=False).status_code == 200, "signing in again afterwards works")

print("\nRESULT:", "FAILED – " + "; ".join(fails) if fails else "PASSED")
sys.exit(1 if fails else 0)

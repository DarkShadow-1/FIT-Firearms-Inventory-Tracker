"""4.6.3: every Location drop-down on the accessory screens has "+ Add new…", and the photo viewer (click a
photo to see it large) works on the accessory page, the accessory Edit screen and a sight/light's edit screen.
Run:  python tests/release_463_test.py        (fresh SQLite database)"""
import io
import os
import re
import sys
import tempfile

tmp = tempfile.mkdtemp(prefix="fit-463-")
os.environ.update({"DATABASE_URL": f"sqlite:///{tmp}/fit.db", "FIT_EDITION": "docker",
                   "FIT_SESSION_SECRET": "s" * 40, "FIT_ENCRYPTION_KEY": "k" * 40,
                   "FIT_DATA_DIR": f"{tmp}/data", "FIT_BACKUP_DIR": f"{tmp}/bk", "FIT_BACKUPS_ENABLED": "false",
                   "FIT_SECURE_COOKIES": "false", "FIT_UPDATE_CHECK": "0", "FIT_BACKUP_PASSWORD": "test-backup-password"})
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from csrf_client import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

from app.db import SessionLocal, init_database  # noqa: E402
init_database()
from app.main import app  # noqa: E402
from app.models import Accessory, Firearm  # noqa: E402

fails = []


def ok(cond, msg):
    print(("  PASS " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)


def jpeg():
    b = io.BytesIO(); Image.new("RGB", (320, 240), (90, 120, 150)).save(b, "JPEG"); return b.getvalue()


c = TestClient(app, base_url="http://testserver")
c.post("/setup", data={"signin_switch": "1", "username": "dave", "password": "correct-horse", "confirm": "correct-horse"})
st = c.post("/lists/styles/quick-add", data={"name": "Pistol"}).json()["id"]
mf = c.post("/lists/manufacturers/quick-add", data={"name": "Glock"}).json()["id"]
om = c.post("/lists/optic-manufacturers/quick-add", data={"name": "Holosun"}).json()["id"]
mo = c.post("/lists/optic-models/quick-add", data={"name": "507C", "optic_manufacturer_id": om}).json()["id"]
c.post("/firearms/new", data={"style_id": st, "manufacturer_id": mf, "model": "G19", "optic_model_id": mo},
       files=[("optic_photos", ("o.jpg", jpeg(), "image/jpeg"))])
c.post("/accessories", data={"name": "Sling", "quantity": "2"}, files=[("photos", ("s.jpg", jpeg(), "image/jpeg"))])
with SessionLocal() as db:
    fid = db.query(Firearm).one().id
    aid = db.query(Accessory).one().id


def loc_ok(html, name="location_id"):
    m = re.search(rf'<select[^>]*name="{name}"[^>]*data-quickadd="locations"[^>]*>(.*?)</select>', html, re.S)
    return bool(m and 'value="__new__">+ Add new…' in m.group(1)) and 'id="quickadd"' in html


pages = {
    "Add accessory (and each row)": ("/accessories", "location_id"),
    "accessory Edit": (f"/accessories/{aid}/edit", "location_id"),
    "Split": (f"/accessories/{aid}/split", "location_id"),
    "Install on firearm": (f"/accessories/{aid}/install", "old_location_id"),
    "sight Edit": (f"/accessories/mounted/{fid}/optic/edit", "location_id"),
    "Move to storage": (f"/accessories/mounted/{fid}/optic/to-storage", "location_id"),
}
for label, (url, name) in pages.items():
    r = c.get(url)
    ok(r.status_code == 200 and loc_ok(r.text, name), f"{label}: Location has + Add new…")
add = c.get("/accessories").text.split("Add accessory")[-1].split("</form>")[0]
ok('data-quickadd="locations"' in add, "… including the Add accessory form itself")
loc = c.post("/lists/locations/quick-add", data={"name": "Range bag"}).json()
ok(loc["name"] == "Range bag", "+ Add new… adds a location")

for label, url in (("accessory page", f"/accessories/{aid}"), ("accessory Edit", f"/accessories/{aid}/edit"),
                   ("sight Edit", f"/accessories/mounted/{fid}/optic/edit"), ("firearm page", f"/firearms/{fid}")):
    h = c.get(url).text
    ok(h.count('<dialog class="viewer" id="viewer">') == 1 and re.search(r'class="gallery[^"]*">.*?<img [^>]*data-full=', h, re.S),
       f"{label}: photos open in the viewer (one viewer on the page)")

print("FAILED: " + "; ".join(fails) if fails else "All 4.6.3 checks passed")
sys.exit(1 if fails else 0)

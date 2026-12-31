"""4.6: accessory photos everywhere an accessory is edited, and photos that follow the item.
  1. The Edit screen of an accessory has the photo section (upload, use a firearm's, datasheet, delete).
  2. A firearm's sight/scope and light/laser can have photos – from the firearm's form, and on their own
     edit screen (Accessories → Edit, or the name / thumbnail in the list).
  3. Adding an accessory can include photos.
  4. Installing an accessory on a firearm moves its photos to the firearm's sight/light (they used to be
     lost), the list shows its thumbnail and links its name, the firearm page shows them, and Move to
     storage brings them back to the accessory.
Run:  python tests/release_460_test.py        (fresh SQLite database)"""
import io
import os
import re
import sys
import tempfile

tmp = tempfile.mkdtemp(prefix="fit-460-")
os.environ.update({"DATABASE_URL": f"sqlite:///{tmp}/fit.db", "FIT_EDITION": "docker",
                   "FIT_SESSION_SECRET": "s" * 40, "FIT_ENCRYPTION_KEY": "k" * 40,
                   "FIT_DATA_DIR": f"{tmp}/data", "FIT_BACKUP_DIR": f"{tmp}/bk", "FIT_BACKUPS_ENABLED": "false",
                   "FIT_SECURE_COOKIES": "false", "FIT_UPDATE_CHECK": "0", "FIT_BACKUP_PASSWORD": "test-backup-password"})
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from csrf_client import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

from app.db import SessionLocal, init_database  # noqa: E402
init_database()
from app.config import settings  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Accessory, AccessoryPhoto, Firearm, Location  # noqa: E402

fails = []


def ok(cond, msg):
    print(("  PASS " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)


def jpeg(color):
    b = io.BytesIO()
    Image.new("RGB", (640, 480), color).save(b, "JPEG")
    return b.getvalue()


def files(field, n, base=0):
    return [(field, (f"p{base + i}.jpg", jpeg(((base + i) * 40 % 255, 90, 160)), "image/jpeg")) for i in range(n)]


def photos_of(aid=None, fid=None, slot=None):
    with SessionLocal() as db:
        q = db.query(AccessoryPhoto)
        q = q.filter(AccessoryPhoto.accessory_id == aid) if aid else q.filter(
            AccessoryPhoto.firearm_id == fid, AccessoryPhoto.slot == slot)
        return [(p.id, p.own_path, p.datasheet_slot) for p in q.order_by(AccessoryPhoto.id)]


c = TestClient(app, base_url="http://testserver")
c.post("/setup", data={"signin_switch": "1", "username": "dave", "password": "correct-horse", "confirm": "correct-horse"})
with SessionLocal() as db:
    db.add(Location(name="Bench")); db.commit()
    bench = db.query(Location).one().id
omfr = c.post("/lists/optic-manufacturers/quick-add", data={"name": "Holosun"}).json()
omod = c.post("/lists/optic-models/quick-add", data={"name": "507C", "optic_manufacturer_id": omfr["id"]}).json()
lmfr = c.post("/lists/light-manufacturers/quick-add", data={"name": "Streamlight"}).json()
lmod = c.post("/lists/light-models/quick-add", data={"name": "TLR-1", "light_manufacturer_id": lmfr["id"]}).json()
style = c.post("/lists/styles/quick-add", data={"name": "Pistol"}).json()["id"]
mfr = c.post("/lists/manufacturers/quick-add", data={"name": "Glock"}).json()["id"]
need = {"style_id": str(style), "manufacturer_id": str(mfr)}

# ---- 3. adding an accessory with photos
page = c.get("/accessories").text
ok('action="/accessories" enctype="multipart/form-data"' in page and 'name="photos" multiple' in page,
   "Add accessory form has Photos")
r = c.post("/accessories", data={"name": "Red dot", "manufacturer": "Trijicon", "model": "RMR", "quantity": "1"},
           files=files("photos", 2))
with SessionLocal() as db:
    rd = db.query(Accessory).filter_by(name="Red dot").one().id
p = photos_of(aid=rd)
ok(len(p) == 2 and [x[2] for x in p] == [1, 2], "added with 2 photos, as datasheet photos 1 and 2")
ok("with 2 photos" in r.text, "message says so")

# ---- 1. the Edit screen has the photo section
page = c.get(f"/accessories/{rd}/edit?back=/accessories").text
ok('id="photos"' in page and f'action="/accessories/{rd}/photos"' in page and 'class="ds-slots"' in page,
   "Edit screen: photo section with upload and datasheet boxes")
ok(page.count('name="back" value="/accessories/' + str(rd) + '/edit?back=/accessories"') >= 3,
   "… whose buttons come back to the Edit screen")
r = c.post(f"/accessories/{rd}/photos", data={"back": f"/accessories/{rd}/edit?back=/accessories"},
           files=files("photos", 1, 5), follow_redirects=False)
ok(r.headers["location"] == f"/accessories/{rd}/edit?back=/accessories#photos", "upload from Edit returns to Edit")
ok(len(photos_of(aid=rd)) == 3, "… and adds the photo")
ok(f'href="/accessories/{rd}"' in c.get("/accessories").text, "list: name and thumbnail still open the accessory page")

# ---- 2. a firearm added with a sight and a light, with their photos, from the firearm form
page = c.get("/firearms/new").text
ok('name="optic_photos"' in page and 'name="light_photos"' in page, "firearm form: Sight / Scope and Light / Laser photos")
r = c.post("/firearms/new", data={**need, "model": "G19", "optic_model_id": str(omod["id"]), "light_model_id": str(lmod["id"]),
                                  "optic_serial": "HS-1"},
           files=files("optic_photos", 2, 10) + files("light_photos", 1, 20), follow_redirects=False)
with SessionLocal() as db:
    fid = db.query(Firearm).filter_by(model="G19").one().id
ok(len(photos_of(fid=fid, slot="optic")) == 2 and len(photos_of(fid=fid, slot="light")) == 1,
   "sight got 2 photos, light got 1")
c.get("/firearms")    # shows (and clears) the messages from adding G19
r = c.post("/firearms/new", data={**need, "model": "No optic"}, files=files("optic_photos", 1, 30))
ok("saved: fill in the sight / scope first" in r.text, "photos for an empty sight are refused with a message")

page = c.get("/accessories").text
row = page.split(f'id="m-optic-{fid}"')[1].split("</tr>")[0]
ok('<img src="/media/' in row and f'/accessories/mounted/{fid}/optic/edit' in row and "<a href" in row.split("<strong>")[0][-200:],
   "list: the mounted sight has a thumbnail and its name opens it")
page = c.get(f"/accessories/mounted/{fid}/light/edit?back=/accessories").text
ok('id="photos"' in page and f'action="/accessories/mounted/{fid}/light/photos"' in page, "sight/light edit screen: photo section")
r = c.post(f"/accessories/mounted/{fid}/light/photos", data={"back": f"/accessories/mounted/{fid}/light/edit"},
           files=files("photos", 1, 40), follow_redirects=False)
ok(len(photos_of(fid=fid, slot="light")) == 2 and r.headers["location"].startswith(f"/accessories/mounted/{fid}/light/edit"),
   "upload on the light's edit screen")
lp = photos_of(fid=fid, slot="light")
r = c.post(f"/accessories/mounted/{fid}/light/photos/{lp[1][0]}", data={"slot": "1"})
ok([x[2] for x in photos_of(fid=fid, slot="light")] == [None, 1], "light: make the 2nd photo Datasheet photo 1")
ok(c.post(f"/accessories/mounted/{fid}/optic/photos/{lp[0][0]}/delete").status_code == 404,
   "a light photo can't be changed through the sight's address")
fpage = c.get(f"/firearms/{fid}").text
ok("Photos of its accessories" in fpage and f"/accessories/mounted/{fid}/optic/edit" in fpage, "firearm page shows them")

# ---- 4. install the red dot (with photos) as the firearm's sight – the photos go with it
r = c.post(f"/accessories/{rd}/install", data={"firearm_id": str(fid), "slot": "optic", "manufacturer": "Trijicon",
                                               "model": "RMR", "old_location_id": str(bench)}, follow_redirects=False)
with SessionLocal() as db:
    ok(db.get(Accessory, rd) is None, "installed: the red dot is now the firearm's sight")
    old = db.query(Accessory).filter(Accessory.name != "Red dot").one()     # the Holosun, now in storage
    old_id = old.id
now = photos_of(fid=fid, slot="optic")
ok(len(now) == 3, "the red dot's 3 photos moved to the firearm's sight (not lost)")
ok(all(os.path.exists(os.path.join(settings.media_dir, x[1])) for x in now), "… their files are still there")
ok(len(photos_of(aid=old_id)) == 2, "the Holosun it replaced went to storage with its 2 photos")
fpage = c.get(f"/firearms/{fid}").text
ok(fpage.count("/media/") >= 6, "firearm page shows the sight's and light's photos")
row = c.get("/accessories").text.split(f'id="m-optic-{fid}"')[1].split("</tr>")[0]
ok('<img src="/media/' in row and "Red dot" in row, "list: the installed red dot still has its thumbnail")

r = c.post(f"/accessories/mounted/{fid}/optic/to-storage", data={"location_id": str(bench)}, follow_redirects=False)
with SessionLocal() as db:
    back = db.query(Accessory).filter_by(name="Red dot").one().id
ok([x[0] for x in photos_of(aid=back)] == [x[0] for x in now], "Move to storage: the photos are back on the accessory")
ok(not photos_of(fid=fid, slot="optic"), "… and off the firearm")
page = c.get(f"/accessories/{back}").text
ok(page.count('<figure id="aphoto-') == 3, "the accessory page shows its 3 photos again")

# ---- deleting cleans up files
paths = [x[1] for x in photos_of(aid=back)]
c.post(f"/accessories/{back}/delete")
ok(not any(os.path.exists(os.path.join(settings.media_dir, p)) for p in paths), "deleting the accessory deletes its photo files")
lpaths = [x[1] for x in photos_of(fid=fid, slot="light")]
c.post(f"/firearms/{fid}/delete", data={"confirm": "001"})
with SessionLocal() as db:
    gone = db.get(Firearm, fid) is None
ok(gone and not any(os.path.exists(os.path.join(settings.media_dir, p)) for p in lpaths),
   "deleting the firearm deletes its light's photo files")

print("FAILED: " + "; ".join(fails) if fails else "All 4.6.0 checks passed")
sys.exit(1 if fails else 0)

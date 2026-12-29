"""4.1: accessory pages (Prev / Next / jump), accessory photos – their own and a firearm's photos used too –,
3 datasheet photos with #1 as the list thumbnail, photos of a firearm's accessories on the firearm page,
the accessory datasheets (reports 9-12) and that Transfer / Reset carry or clear all of it.
Run:  python tests/release_410_test.py        (fresh SQLite database; makes PDFs with WeasyPrint)"""
import io
import os
import re
import sys
import tempfile
from pathlib import Path

tmp = tempfile.mkdtemp(prefix="fit-410-")
os.environ.update({"DATABASE_URL": f"sqlite:///{tmp}/fit.db", "FIT_EDITION": "docker",
                   "FIT_SESSION_SECRET": "s" * 40, "FIT_ENCRYPTION_KEY": "k" * 40,
                   "FIT_DATA_DIR": f"{tmp}/data", "FIT_BACKUP_DIR": f"{tmp}/bk", "FIT_BACKUPS_ENABLED": "false",
                   "FIT_SECURE_COOKIES": "false", "FIT_UPDATE_CHECK": "0", "FIT_BACKUP_PASSWORD": "test-backup-password"})
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
from csrf_client import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

from app.db import SessionLocal, init_database  # noqa: E402
init_database()
from app.config import settings  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Accessory, AccessoryPhoto, Firearm, Photo  # noqa: E402

fails = []


def ok(cond, msg):
    print(("  PASS " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)


def jpeg(color, size=(800, 600)):
    b = io.BytesIO()
    Image.new("RGB", size, color).save(b, "JPEG")
    return b.getvalue()


c = TestClient(app, base_url="http://testserver")
c.post("/setup", data={"signin_switch": "1", "username": "dave", "password": "correct-horse", "confirm": "correct-horse"})

# a firearm with 2 photos, and 3 accessories (A–Z: "Case", "Light", "Magazine")
with SessionLocal() as db:
    from app.lookups import seed_defaults
    from app.models import Manufacturer, Style
    seed_defaults(db)
    m = Manufacturer(name="Maker A"); db.add(m); db.flush()
    f = Firearm(record_number="001", model="Compact", manufacturer_id=m.id, style_id=db.query(Style).first().id)
    db.add(f); db.flush()
    fid = f.id
    for name in ("Light", "Magazine", "Case"):
        db.add(Accessory(name=name, cost=10, quantity=1, firearm_id=fid if name != "Case" else None))
    db.commit()
    ids = {a.name: a.id for a in db.query(Accessory)}
c.post(f"/firearms/{fid}/photos", files=[("photos", ("left.jpg", jpeg((200, 0, 0)), "image/jpeg")),
                                         ("photos", ("right.jpg", jpeg((0, 200, 0)), "image/jpeg"))])
with SessionLocal() as db:
    fphotos = [p.id for p in db.query(Photo).filter(Photo.firearm_id == fid).order_by(Photo.id)]
ok(len(fphotos) == 2, "the firearm has 2 photos")

L, M, C = ids["Light"], ids["Magazine"], ids["Case"]

# ---- the accessory page: Prev / Next / jump, A–Z --------------------------------------------------------
r = c.get(f"/accessories/{L}")
ok(r.status_code == 200 and "2 of 3" in r.text and "data-jump-acc" in r.text, "accessory page: position 2 of 3 and a jump list")
ok(re.search(rf'href="/accessories/{C}"\s*>◀ Prev', r.text) and re.search(rf'href="/accessories/{M}"\s*>Next ▶', r.text),
   "Prev / Next follow A–Z by name")
ok(f'/reports/accessory/{L}.pdf' in r.text and f'/reports/accessory/{L}.pdf?np=1' in r.text, "datasheet buttons with and without prices")
ok(c.get("/accessories/99999").status_code == 404, "unknown accessory: 404")

# ---- its own photos --------------------------------------------------------------------------------------
r = c.post(f"/accessories/{L}/photos", files=[("photos", (f"l{n}.jpg", jpeg((n * 60, 50, 200)), "image/jpeg")) for n in range(4)],
           follow_redirects=True)
ok("Uploaded 4 photos" in r.text, "upload 4 photos")
with SessionLocal() as db:
    a = db.get(Accessory, L)
    own = [p for p in a.photos]
    ok(len(own) == 4 and [p.datasheet_slot for p in own] == [1, 2, 3, None], "the first 3 fill datasheet photos 1–3")
    ok(all((settings.media_dir / p.path).exists() and p.path.startswith(f"accessories/{L}/") for p in own),
       "stored under media/accessories/<id>/")
    ok((settings.media_dir / own[0].path).read_bytes()[:3] != b"\xff\xd8\xff", "… encrypted on disk")
    first = own[0]
r = c.get(f"/media/{first.thumb_path}")
ok(r.status_code == 200 and r.content[:2] == b"\xff\xd8", "its photos are served (decrypted) to FIT's pages")
r = c.get("/accessories")
ok(f'href="/accessories/{L}" class="listthumb"><img src="/media/{first.thumb_path}"' in r.text,
   "Accessories list: Datasheet photo 1 is the thumbnail")

# rotate its own photo; drag order; the list thumbnail follows photo 1
r = c.post(f"/accessories/{L}/photos/{own[0].id}/rotate", data={"dir": "right"}, headers={"X-Requested-With": "fetch"})
ok(r.status_code == 200 and r.json()["thumb"] != f"/media/{first.thumb_path}", "turn one of its photos")
c.post(f"/accessories/{L}/datasheet-photos", data={"slot1": str(own[3].id), "slot2": str(own[0].id), "slot3": ""})
with SessionLocal() as db:
    a = db.get(Accessory, L)
    slots = {p.id: p.datasheet_slot for p in a.photos}
    ok(slots[own[3].id] == 1 and slots[own[0].id] == 2 and slots[own[1].id] is None, "drag photos into datasheet boxes")
    ok(a.list_photo.id == own[3].id, "the list thumbnail is now the new photo 1")

# ---- a firearm's photos used for the accessory too ----------------------------------------------------------
r = c.get(f"/accessories/{L}")
ok(f'value="{fphotos[0]}"' in r.text and "Use a firearm's photos" in r.text, "the firearm's photos are offered")
r = c.post(f"/accessories/{L}/photos/use", data={"photo_ids": [str(fphotos[0])]}, follow_redirects=True)
ok("Added 1 photo from the firearm" in r.text, "use one of the firearm's photos")
with SessionLocal() as db:
    b = db.query(AccessoryPhoto).filter(AccessoryPhoto.accessory_id == L, AccessoryPhoto.photo_id == fphotos[0]).one()
    fp = db.get(Photo, fphotos[0])
    ok(b.borrowed and b.path == fp.path and b.own_path is None, "it's the same file, not a copy")
    bid = b.id
c.post(f"/accessories/{L}/photos/{bid}", data={"slot": "3"})
r = c.get(f"/accessories/{L}")
ok(f'value="{fphotos[0]}"' not in r.text.split("Use a firearm's photos")[1] and "From 001" in r.text,
   "an accessory isn't offered a photo it already uses; it's marked as the firearm's")

# ---- the firearm page shows its accessories' photos ---------------------------------------------------------
r = c.get(f"/firearms/{fid}")
ok("Photos of its accessories" in r.text and r.text.count('class="gallery acc-gallery"') == 1,
   "firearm page: photos of its accessories (only the ones that have photos)")
ok('href="/accessories/%d">Open</a>' % L in r.text and 'class="acc-photos"' in r.text, "linked accessories: thumbnails and Open")

# ---- datasheets: reports 9–12 ----------------------------------------------------------------------------
r = c.get("/reports")
for t in ("All Individual Accessory Datasheets", "Single Accessory Datasheet",
          "All Individual Accessory Datasheets w/No Price", "Single Accessory Datasheet w/No Price"):
    ok(t in r.text, f"Reports: {t}")
ok(r.text.count('>9</span>') == 1 and r.text.count('>12</span>') == 1, "numbered 9 to 12")
html = c.get(f"/reports/print/accessory/{L}").text
ok("Price (each):" in html and "Total Price:" in html and html.count('<div class="pbox"><img') == 3,
   "datasheet with prices: 3 photos and the prices")
html_np = c.get(f"/reports/print/accessory/{L}?np=1").text
ok("Price" not in html_np and "$" not in html_np, "datasheet without prices: no prices at all")
r = c.get(f"/reports/accessory/{L}.pdf?dl=1")
ok(r.status_code == 200 and r.content.startswith(b"%PDF") and "Accessory%20-%20Light" in r.headers["content-disposition"],
   "single accessory datasheet PDF")
r = c.get("/reports/accessories-all.pdf?np=1")
ok(r.status_code == 200 and r.content.startswith(b"%PDF"), "all accessory datasheets (no prices) PDF")
try:
    from pypdf import PdfReader
    pages = PdfReader(io.BytesIO(r.content)).pages
    ok(len(pages) == 3, f"one page per accessory ({len(pages)})")
except ImportError:
    pass

# ---- removing and deleting ---------------------------------------------------------------------------------
c.post(f"/accessories/{L}/photos/{bid}/delete")
with SessionLocal() as db:
    ok(db.get(AccessoryPhoto, bid) is None and db.get(Photo, fphotos[0]) is not None,
       "Remove: taken off the accessory, the firearm keeps its photo")
c.post(f"/accessories/{L}/photos/use", data={"photo_ids": [str(fphotos[1])]})
c.post(f"/firearms/{fid}/photos/{fphotos[1]}/delete")
with SessionLocal() as db:
    ok(db.query(AccessoryPhoto).filter(AccessoryPhoto.photo_id == fphotos[1]).count() == 0,
       "deleting the firearm's photo removes it from the accessory too")
    path = Path(settings.media_dir / db.get(AccessoryPhoto, own[1].id).path)
c.post(f"/accessories/{L}/photos/{own[1].id}/delete")
ok(not path.exists(), "Delete (its own photo): the file is deleted")

# ---- Transfer carries accessory photos, Reset clears them ------------------------------------------------
from app.services import transfer, backup  # noqa: E402
out = Path(tmp) / "t.fit"
with SessionLocal() as db:
    before = sorted((p.own_path or "", p.datasheet_slot or 0) for p in db.query(AccessoryPhoto))
    meta = transfer.export_file(db, "transfer-password", out)
ok(meta["counts"].get("accessory_photos") == len(before) == 3, "Transfer export counts the accessory photos")
with SessionLocal() as db:
    backup.reset_database(db)
    db.commit()
from app.services import media  # noqa: E402
media.wipe_all_media()
with SessionLocal() as db:
    ok(db.query(AccessoryPhoto).count() == 0 and not any((settings.media_dir / "accessories").rglob("*.jpg")),
       "Reset: accessory photos gone")
transfer.open_file(out, "transfer-password", "tok410")
with SessionLocal() as db:
    transfer.apply(db, "tok410", make_backup=False)
with SessionLocal() as db:
    after = sorted((p.own_path or "", p.datasheet_slot or 0) for p in db.query(AccessoryPhoto))
    ok(after == before, "Transfer import: accessory photos and their datasheet places are back")
    ok(all((settings.media_dir / p).exists() for p, _ in after), "… with their files")
r = c.get(f"/accessories/{L}")
ok(r.status_code == 200 and "Datasheet 1" in r.text, "the accessory page works after the import")

# deleting an accessory deletes its own photo files
c.post(f"/accessories/{L}/delete")
ok(not (settings.media_dir / "accessories" / str(L)).exists(), "deleting an accessory deletes its photos' folder")
ok(re.search(r"<h1>Accessories", c.get("/accessories").text) is not None, "Accessories list still fine")

# ---- security fixes from code scanning (4.1) ------------------------------------------------------------
from app.web import safe_path  # noqa: E402
for u, want in (("/firearms?x=1#y", "/firearms?x=1#y"), ("//evil.example", "/"), ("/\\evil.example", "/"),
                ("\\\\evil.example", "/"), ("https://evil.example/", "/"), ("javascript:alert(1)", "/"),
                ("/a\r\nSet-Cookie: x", "/"), ("", "/")):
    ok(safe_path(u) == want, f"redirects stay inside FIT: {u!r} -> {safe_path(u)!r}")
settings.edition = "windows"                     # the backup-folder box is only in the apps
try:
    r = c.post("/admin/backup-folder", data={"folder": "relative/folder"}, follow_redirects=True)
    ok("full path" in r.text, "backup folder: a relative path is refused")
    r = c.post("/admin/backup-folder", data={"folder": str(settings.data_dir / "inside")}, follow_redirects=True)
    ok("outside FIT" in r.text and not (settings.data_dir / "inside").exists(), "backup folder: not inside FIT's data folder")
    good = Path(tmp) / "my backups"
    r = c.post("/admin/backup-folder", data={"folder": str(good)}, follow_redirects=True)
    ok(good.is_dir() and settings.backup_dir == good, "backup folder: a real folder of your own still works")
finally:
    settings.edition = "docker"
r = c.post("/lists/optic-models/quick-add", data={"name": "X1"})
ok(r.status_code == 400 and "first" in r.json().get("error", ""), "list quick-add: a plain FIT message, nothing internal")
bad = Path(tmp) / "bad.fit"
bad.write_bytes(b"not a transfer file at all")
r = c.post("/admin/transfer/import", files={"file": ("bad.fit", bad.read_bytes(), "application/octet-stream")},
           data={"password": "whatever-password"}, follow_redirects=True)
ok("not a FIT transfer file" in r.text and "Traceback" not in r.text, "Transfer: a damaged file gets a plain FIT message")

print("ALL PASSED" if not fails else f"FAILED: {fails}")
sys.exit(1 if fails else 0)

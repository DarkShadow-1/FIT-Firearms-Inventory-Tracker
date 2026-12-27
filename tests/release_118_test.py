"""1.18: GPS removal, backup warnings, firearms list filters, search, photo rotate/datasheet slots,
sight/light swap (move to storage / install) and item history.
Run:  python tests/release_118_test.py      (fresh SQLite database in a temp folder)"""
import io
import os
import re
import sys
import tempfile
from datetime import datetime, timedelta

tmp = tempfile.mkdtemp(prefix="fit-118-")
os.environ.update({
    "DATABASE_URL": f"sqlite:///{tmp}/fit.db", "FIT_EDITION": "windows",
    "FIT_SESSION_SECRET": "s" * 40, "FIT_ENCRYPTION_KEY": "k" * 40,
    "FIT_DATA_DIR": f"{tmp}/data", "FIT_BACKUP_DIR": f"{tmp}/data/bk", "FIT_BACKUPS_ENABLED": "true",
    "FIT_BACKUP_PASSWORD": "backup-pw-123", "FIT_SECURE_COOKIES": "false", "FIT_PDF_ENGINE": "chromium",
})
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from csrf_client import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

from app.db import SessionLocal, init_database  # noqa: E402
init_database()
from app.main import app  # noqa: E402
from app.models import (Accessory, AppMeta, Caliber, Firearm, ItemHistory, Location, Manufacturer,  # noqa: E402
                        OpticManufacturer, OpticModel, Photo, Style)
from app.services import history, media  # noqa: E402

fails = []


def ok(cond, msg):
    print(("  PASS " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)


def flashes(r):
    return re.findall(r'class="flash[^"]*">(.*?)</div>', r.text, re.S)


def gps_photo(w=400, h=200):
    img = Image.new("RGB", (w, h), (140, 40, 40))
    ex = Image.Exif()
    ex[0x0132] = "2026:05:01 10:00:00"
    ex[media.GPS_IFD] = {1: "N", 2: (38.0, 53.0, 0.0), 3: "W", 4: (77.0, 2.0, 0.0)}
    b = io.BytesIO(); img.save(b, "JPEG", exif=ex.tobytes(), quality=90)
    return b.getvalue()


def has_gps(path):
    return bool(Image.open(path).getexif().get_ifd(media.GPS_IFD))


with SessionLocal() as db:
    safe, bench = Location(name="Gun Safe"), Location(name="Workbench")
    st, mf = Style(name="Pistol"), Manufacturer(name="Glock")
    c9, c556 = Caliber(name="9mm"), Caliber(name="5.56")
    om = OpticManufacturer(name="Trijicon"); db.add(om); db.flush()
    rmr = OpticModel(name="RMR", optic_manufacturer_id=om.id)
    db.add_all([safe, bench, st, mf, c9, c556, rmr]); db.flush()
    g19 = Firearm(record_number="001", style_id=st.id, manufacturer_id=mf.id, model="G19", caliber_id=c9.id,
                  location_id=safe.id, price_paid=500, optic_model_id=rmr.id, optic_serial="RMR-111", optic_cost=450)
    g17 = Firearm(record_number="002", style_id=st.id, manufacturer_id=mf.id, model="G17", caliber_id=c556.id,
                  location_id=bench.id, price_paid=550)
    db.add_all([g19, g17]); db.commit()
    G19, G17, SAFE, BENCH, C9 = g19.id, g17.id, safe.id, bench.id, c9.id

with TestClient(app) as c:
    c.post("/setup", data={"signin_switch": "1", "require_signin": "on", "username": "dave",
                           "password": "correct-horse", "confirm": "correct-horse"})
    c.post("/login", data={"username": "dave", "password": "correct-horse", "next": "/"})

    print("GPS")
    c.post(f"/firearms/{G19}/photos", files=[("photos", ("IMG_1.jpg", gps_photo(), "image/jpeg")),
                                             ("photos", ("IMG_2.jpg", gps_photo(), "image/jpeg"))])
    with SessionLocal() as db:
        ph = db.query(Photo).filter_by(firearm_id=G19).order_by(Photo.id).all()
        ok(len(ph) == 2 and not any(has_gps(media.abs_path(p.path)) for p in ph), "uploaded originals have no location")
        ok(Image.open(media.abs_path(ph[0].path)).getexif().get(0x0132) == "2026:05:01 10:00:00", "date taken kept")
        # an old photo stored with a location (from before this version)
        media.abs_path(ph[1].path).write_bytes(gps_photo())
        db.query(AppMeta).filter_by(key="photos_gps_removed").delete(); db.commit()
        n = media.clean_photos_once(db)
        ok(n == 1 and not has_gps(media.abs_path(ph[1].path)), f"existing photos cleaned once ({n})")
        ok(media.clean_photos_once(db) == 0, "clean-up runs only once")
        P1, P2 = ph[0].id, ph[1].id

    print("Photo tools")
    with SessionLocal() as db:
        old = db.get(Photo, P1).thumb_path
    r = c.post(f"/firearms/{G19}/photos/{P1}/rotate", data={"dir": "right"}, headers={"X-Requested-With": "fetch"})
    with SessionLocal() as db:
        p = db.get(Photo, P1)
        dims = Image.open(media.abs_path(p.display_path)).size
        ok(r.status_code == 200 and p.thumb_path != old and dims[1] > dims[0], f"rotated right: new files, now portrait {dims}")
        ok(not media.abs_path(old).exists(), "old copies removed")
        ok(not has_gps(media.abs_path(p.path)), "rotated original still has no location")
    c.post(f"/firearms/{G19}/datasheet-photos", data={"slot1": str(P2), "slot2": "", "slot3": str(P1)})
    with SessionLocal() as db:
        ok(db.get(Photo, P2).datasheet_slot == 1 and db.get(Photo, P1).datasheet_slot == 3, "datasheet slots set by drag")
    ok('class="ds-slot"' in c.get(f"/firearms/{G19}").text, "datasheet slots shown on the firearm page")

    print("Backup warnings")
    with SessionLocal() as db:
        m = db.get(AppMeta, "last_backup") or AppMeta(key="last_backup", value="")
        m.value = (datetime.now() - timedelta(days=5)).isoformat(timespec="seconds"); db.merge(m); db.commit()
    d = c.get("/").text
    ok("No backup for 5 days" in d, "stale backup warning after 5 days")
    ok("same drive as FIT" in d, "same-drive warning (backup folder inside FIT's folder)")
    with SessionLocal() as db:
        m = db.get(AppMeta, "last_backup"); m.value = datetime.now().isoformat(timespec="seconds"); db.commit()
    ok("No backup for" not in c.get("/").text, "no stale warning after a fresh backup")

    print("Firearms list")
    page = c.get("/firearms", params={"caliber": C9}).text
    ok("G19" in page and "G17" not in page, "caliber filter")
    page = c.get("/firearms", params={"location": BENCH}).text
    ok("G17" in page and "G19" not in page, "location filter")
    ok('data-sortable="firearms"' in page and "listthumb" in page, "sortable headings and photo column")

    print("Search")
    r = c.get("/search", params={"q": "rmr111"}).text
    ok("Firearms" in r and "Sights &amp; lights" in r and "<mark>" in r, "serial found without the dash, highlighted")
    c.post(f"/firearms/{G17}/edit", data={"style_id": "1", "manufacturer_id": "1", "model": "G17", "price_paid": "550",
                                          "work_form": "1", "work_id": "", "work_company": "Battle Arms",
                                          "work_desc": "Slide milled", "work_date": "", "work_cost": "250"})
    r = c.get("/search", params={"q": "battle arms"}).text
    ok("Work performed" in r and "Slide milled" in r, "work performed found")
    ok("Nothing matches" in c.get("/search", params={"q": "zzzqq"}).text, "no results message")

    print("History + swap")
    c.post("/accessories", data={"name": "TLR-7", "manufacturer": "Streamlight", "model": "TLR-7A", "serial_number": "SL-77",
                                 "cost": "130", "location_id": str(BENCH)})
    with SessionLocal() as db:
        tlr = db.query(Accessory).filter_by(name="TLR-7").one(); TLR = tlr.id
    c.post(f"/accessories/{TLR}", data={"name": "TLR-7", "manufacturer": "Streamlight", "model": "TLR-7A",
                                        "serial_number": "SL-77", "cost": "130", "location_id": str(SAFE), "quantity": "1"})
    with SessionLocal() as db:
        texts = [h.text for h in history.for_accessory(db, TLR)]
    ok(texts[:1] == ["Added – at Workbench"] and "Moved from Workbench to Gun Safe" in texts, f"history: {texts}")

    # move the G19's RMR to storage
    ok("Move to storage" in c.get(f"/accessories/mounted/{G19}/optic/edit").text, "Move to storage on the sight page")
    r = c.post(f"/accessories/mounted/{G19}/optic/to-storage", data={"location_id": str(BENCH)})
    with SessionLocal() as db:
        f = db.get(Firearm, G19)
        rmr_acc = next(a for a in db.query(Accessory).all() if a.serial_number == "RMR-111")
        ok(f.optic_model_id is None and f.optic_serial is None and f.optic_cost is None, "firearm's sight cleared")
        ok(rmr_acc.manufacturer == "Trijicon" and rmr_acc.model == "RMR" and str(rmr_acc.cost) == "450.00"
           and rmr_acc.location.name == "Workbench", "sight is now an accessory on the Workbench")
        ok(any("Taken off" in h.text for h in history.for_accessory(db, rmr_acc.id)), "its history says it was taken off")
        RMR_ACC = rmr_acc.id

    # install the TLR-7 on the G19 as its light (no light yet)
    r = c.post(f"/accessories/{TLR}/install", data={"firearm_id": str(G19), "slot": "light",
                                                     "manufacturer": "Streamlight", "model": "TLR-7A"})
    with SessionLocal() as db:
        f = db.get(Firearm, G19)
        ok(f.light_model_name == "TLR-7A" and f.light_manufacturer_name == "Streamlight" and f.light_serial == "SL-77"
           and str(f.light_cost) == "130.00", "TLR-7 is the G19's light")
        ok(db.get(Accessory, TLR) is None, "and no longer a separate accessory")
        mh = [h.text for h in history.for_mounted(db, G19, "light")]
        ok(mh and mh[0] == "Added – at Workbench" and "Installed on" in mh[-1], f"history followed it: {mh}")

    # put the RMR back on the G19 (sight), then swap in a second one: the RMR goes back to storage
    c.post(f"/accessories/{RMR_ACC}/install", data={"firearm_id": str(G19), "slot": "optic", "manufacturer": "Trijicon", "model": "RMR"})
    c.post("/accessories", data={"name": "Holosun 507C", "manufacturer": "Holosun", "model": "507C", "serial_number": "HS-5",
                                 "cost": "300", "location_id": str(SAFE)})
    with SessionLocal() as db:
        hs = db.query(Accessory).filter_by(name="Holosun 507C").one().id
    r = c.post(f"/accessories/{hs}/install", data={"firearm_id": str(G19), "slot": "optic", "manufacturer": "Holosun",
                                                   "model": "507C", "old_location_id": str(SAFE)})
    ok(any("replaced" in f_ for f_ in flashes(r)), "install says what it replaced")
    with SessionLocal() as db:
        f = db.get(Firearm, G19)
        back = next(a for a in db.query(Accessory).all() if a.serial_number == "RMR-111")
        ok(f.optic_model_name == "507C" and back.location.name == "Gun Safe", "Holosun on the G19, RMR back in the Gun Safe")
        bt = [h.text for h in history.for_accessory(db, back.id)]
        ok(any("Taken off" in t for t in bt) and any("Installed on" in t for t in bt) and "Replaced by" in bt[-1],
           f"the RMR's full history: {bt}")
    ds = c.get(f"/reports/print/datasheet/{G19}").text
    ok("507C" in ds and "TLR-7A" in ds, "datasheet shows the new sight and light")

    # one of a quantity
    c.post("/accessories", data={"name": "Light", "manufacturer": "Surefire", "model": "X300", "quantity": "3", "cost": "300"})
    with SessionLocal() as db:
        lq = db.query(Accessory).filter_by(name="Light").one().id
    c.post(f"/accessories/{lq}/install", data={"firearm_id": str(G17), "slot": "light", "manufacturer": "Surefire", "model": "X300"})
    with SessionLocal() as db:
        ok(db.get(Accessory, lq).qty == 2 and db.get(Firearm, G17).light_model_name == "X300", "one of 3 installed, 2 left")

    # backfill from the audit log
    with SessionLocal() as db:
        db.query(ItemHistory).delete(); db.query(AppMeta).filter_by(key="history_backfilled").delete(); db.commit()
        n = history.backfill_once(db)
        ok(n > 0 and history.for_accessory(db, lq), f"history rebuilt from the audit log ({n} entries)")

    from app.services import transfer
    ok("item_history" in [t.name for t in transfer._tables()], "Transfer includes history")

print("\nRESULT:", "FAILED – " + "; ".join(fails) if fails else "PASSED")
sys.exit(1 if fails else 0)

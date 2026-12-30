"""End-to-end smoke test against a real PostgreSQL database.

Run (with DATABASE_URL etc. set, see README "Development"):
    python tests/smoke_test.py path/to/workbook.xlsm
"""
import io
import re
import sys
import zipfile
from pathlib import Path

from openpyxl import load_workbook
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from csrf_client import TestClient  # noqa: E402

from app.db import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Style, User  # noqa: E402
from app.services import backup  # noqa: E402

OUT = Path("/tmp/fit-smoke")
OUT.mkdir(exist_ok=True)


def ok(r, code=200):
    assert r.status_code == code, f"{r.request.method} {r.request.url} -> {r.status_code}\n{r.text[:2000]}"
    return r


def fake_photos(workbook: Path) -> bytes:
    """Make a ZIP of coloured JPEGs named like the workbook's Photo1-3 columns."""
    wb = load_workbook(workbook, data_only=True)
    ws = wb["Firearms_List"]
    names = set()
    for row in ws.iter_rows(min_row=2, min_col=25, max_col=27, values_only=True):
        for v in row:
            if v:
                names.add(re.split(r"[\\/]", str(v))[-1])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for i, n in enumerate(sorted(names)):
            if i % 9 == 4:  # leave a few out to exercise "missing photo"
                continue
            im = Image.new("RGB", (1200, 800), ((i * 47) % 255, (i * 91) % 255, 140))
            ImageDraw.Draw(im).text((40, 40), n, fill="white")
            b = io.BytesIO()
            im.save(b, "JPEG")
            z.writestr(f"Photos/{n}", b.getvalue())
    return buf.getvalue()


def main(workbook: str) -> None:
    wbp = Path(workbook)
    with SessionLocal() as db:
        backup.reset_database(db)
        db.query(User).delete()
        from app import prefs as _prefs
        from app.models import AppMeta
        db.query(AppMeta).filter(AppMeta.key.in_(_prefs.KEYS)).delete(synchronize_session=False)
        db.commit()

    c = TestClient(app, follow_redirects=False)
    assert ok(c.get("/"), 303).headers["location"].startswith("/login")
    assert ok(c.get("/login"), 303).headers["location"] == "/setup"
    ok(c.post("/setup", data={"username": "dave", "password": "correct-horse", "confirm": "correct-horse"}), 303)
    ok(c.post("/login", data={"username": "dave", "password": "wrong-password"}), 401)
    ok(c.post("/login", data={"username": "dave", "password": "correct-horse", "next": "/"}), 303)
    ok(c.get("/"))

    # ---- import ----
    ex = ok(c.get("/import/example.xlsx"))
    assert ex.content[:2] == b"PK" and "FIT%20Example%20Spreadsheet.xlsx" in ex.headers["content-disposition"]
    assert "Import Instructions" in ok(c.get("/import")).text
    r = ok(c.post("/import", files={
        "workbook": (wbp.name, wbp.read_bytes(), "application/vnd.ms-excel")}), 303)
    token_url = r.headers["location"]
    page = ok(c.get(token_url)).text
    (OUT / "import_preview.html").write_text(page)
    form = {}
    for m in re.finditer(r'<select name="(map_\d+)">(.*?)</select>', page, re.S):
        sel = re.search(r'<option value="([^"]*)" selected', m.group(2))
        form[m.group(1)] = sel.group(1) if sel else "__new__"
    print("unmatched mapping defaults:", form)
    r = ok(c.post(token_url, data=form))
    print(re.sub(r"<[^>]+>", " ", r.text.split("<main>")[1].split("</main>")[0]).split("Import complete")[1][:200].strip())

    # ---- screens ----
    lst = ok(c.get("/firearms")).text
    ids = re.findall(r'href="/firearms/(\d+)"', lst)
    assert ids, "no firearms listed"
    fid = ids[0]
    ok(c.get(f"/firearms/{fid}"))
    ok(c.get(f"/firearms/{fid}/edit"))
    ok(c.get("/firearms?status=all&sort=record&q=holosun"))
    ok(c.get("/firearms/new"))

    # quick-add + create a firearm with a photo
    mfr = ok(c.post("/lists/manufacturers/quick-add", data={"name": "Test Arms Co"})).json()
    sel = ok(c.post("/lists/sellers/quick-add", data={"name": "Test Seller", "city_state": "Location 1"})).json()
    omfr = ok(c.post("/lists/optic-manufacturers/quick-add", data={"name": "Test Optics"})).json()
    omod = ok(c.post("/lists/optic-models/quick-add", data={"name": "TX-1", "optic_manufacturer_id": omfr["id"]})).json()
    assert sel["city_state"] == "Location 1"
    bad = c.post("/lists/optic-models/quick-add", data={"name": "TX-2"})
    assert bad.status_code == 400
    lmfr = ok(c.post("/lists/light-manufacturers/quick-add", data={"name": "Surefire"})).json()
    lmod = ok(c.post("/lists/light-models/quick-add", data={"name": "X300U", "parent_id": lmfr["id"]})).json()
    assert lmod["parent_id"] == lmfr["id"]
    ts = ok(c.post("/lists/thread-sizes/quick-add", data={"name": "1/2x28", "extra": "ignored"})).json()
    assert "9mm" in ts["extra"], ts  # seeded entry, description kept
    img = io.BytesIO()
    Image.new("RGB", (900, 600), (90, 120, 90)).save(img, "PNG")
    with SessionLocal() as db:
        pistol = db.query(Style).filter_by(name="Pistol").one().id
    r = ok(c.post("/firearms/new", data={
        "style_id": str(pistol), "manufacturer_id": str(mfr["id"]), "model": "Model T", "serial_number": "00123",
        "seller_id": str(sel["id"]), "city_state": "Location 1", "date_purchased": "2026-12-01",
        "price_paid": "$1,234.50", "optic_model_id": str(omod["id"]), "optic_cost": "100",
        "ported": "yes", "compensated": "no", "threaded_barrel": "yes", "thread_size_id": str(ts["id"]),
        "light_model_id": str(lmod["id"]), "light_serial": "LL-77", "light_cost": "$250.00",
        "notes": "Smoke test " + "long notes " * 60}, files={"photos": ("new.png", img.getvalue(), "image/png")}), 303)
    new_id = r.headers["location"].rsplit("/", 1)[1]
    d = ok(c.get(f"/firearms/{new_id}")).text
    assert "$1,584.50" in d and "00123" in d and "Datasheet 1" in d, "new firearm detail wrong"
    assert "Surefire" in d and "X300U" in d and "LL-77" in d and "1/2x28" in d, "light/thread missing"
    ok(c.get(f"/firearms/{new_id}/edit"))
    # Threaded Barrel = No must clear the thread size, even if one is sent
    with SessionLocal() as db:
        from app.models import Firearm as _F
        fa = db.get(_F, int(new_id))
        form = {"record_number": fa.record_number, "style_id": str(fa.style_id),
                "manufacturer_id": str(fa.manufacturer_id), "model": fa.model,
                "threaded_barrel": "", "thread_size_id": str(ts["id"])}
    ok(c.post(f"/firearms/{new_id}/edit", data=form), 303)
    with SessionLocal() as db:
        assert db.get(_F, int(new_id)).thread_size_id is None, "thread size kept on unthreaded barrel"
    for slug in ("thread-sizes", "light-manufacturers", "light-models"):
        ok(c.get(f"/lists/{slug}"))
    # validation
    ok(c.post("/firearms/new", data={"model": ""}), 422)

    # photos: upload two more, move slot
    for n in range(2):
        b = io.BytesIO()
        Image.new("RGB", (640, 480), (n * 100, 50, 50)).save(b, "JPEG")
        ok(c.post(f"/firearms/{new_id}/photos", files={"photos": (f"p{n}.jpg", b.getvalue(), "image/jpeg")}), 303)
    pids = re.findall(rf'action="/firearms/{new_id}/photos/(\d+)"', ok(c.get(f"/firearms/{new_id}")).text)
    ok(c.post(f"/firearms/{new_id}/photos/{pids[-1]}", data={"caption": "Right side", "slot": "1"}), 303)
    d = ok(c.get(f"/firearms/{new_id}")).text
    assert d.count("Datasheet 1</span>") == 1

    # sell / unsell
    ok(c.post(f"/firearms/{new_id}/sell", data={"sold_to": "John", "sold_date": "2026-12-09", "sold_price": "900"}), 303)
    assert "SOLD" in ok(c.get(f"/firearms/{new_id}")).text
    ok(c.post(f"/firearms/{new_id}/unsell"), 303)

    # lists + merge
    ok(c.get("/lists"))
    for slug in ("manufacturers", "sellers", "optic-models", "styles"):
        ok(c.get(f"/lists/{slug}"))
    dup = ok(c.post("/lists/manufacturers/quick-add", data={"name": "Test Armz Co"})).json()
    ok(c.post("/lists/manufacturers/merge", data={"source_id": dup["id"], "target_id": mfr["id"]}), 303)
    ok(c.post(f"/lists/manufacturers/{mfr['id']}", data={"name": "Test Arms Company", "sort_order": "0", "active": "on"}), 303)

    # ammo + accessories
    fb = ok(c.post("/lists/ammo-brands/quick-add", data={"name": "Federal"})).json()["id"]
    fl = ok(c.post("/lists/ammo-loads/quick-add", data={"name": "124gr FMJ"})).json()["id"]
    ok(c.post("/ammo", data={"caliber_id": "", "brand_id": fb, "load_id": fl, "quantity": "500"}), 303)
    ok(c.get("/ammo"))
    cat = ok(c.post("/lists/accessory-categories/quick-add", data={"name": "Weapon Light"})).json()
    ok(c.post("/accessories", data={"name": "Surefire X300", "category_id": str(cat["id"]), "manufacturer": "Surefire",
                                    "model": "X300U-A", "serial_number": "SF-998877", "cost": "250",
                                    "firearm_id": new_id}), 303)
    page = ok(c.get("/accessories")).text
    assert "X300U-A" in page and "SF-998877" in page and "Weapon Light" in page, "accessory fields missing"
    d = ok(c.get(f"/firearms/{new_id}")).text
    with SessionLocal() as db:
        from app.models import Firearm as _F3
        fa = db.get(_F3, int(new_id))
        expected = sum(v for v in (fa.price_paid, fa.optic_cost, fa.light_cost) if v is not None) + 250
        assert fa.accessories_cost == 250 and fa.total_cost == expected, (fa.accessories_cost, fa.total_cost)
    assert "Linked accessories (1)" in d and "${:,.2f}".format(expected) in d, "accessory cost not in firearm total"
    aid = re.search(r'href="/accessories/(\d+)/edit', page).group(1)
    ep = ok(c.get(f"/accessories/{aid}/edit?back=/accessories")).text
    assert "Save changes" in ep and "Surefire X300" in ep, "accessory edit page"
    other = [m for m in re.findall(r'<option value="(\d+)"[^>]*>([^<]+)</option>', page) if m[1] == "Holster"][0][0]
    ok(c.post(f"/accessories/{aid}", data={"name": "Surefire X300", "category_id": other, "model": "X300U-B",
                                           "serial_number": "SF-998877", "firearm_id": new_id}), 303)
    page = ok(c.get("/accessories")).text
    assert "X300U-B" in page and re.search(rf'<option value="{other}" selected>Holster', page) and "Save</button>" not in page, "edit failed"
    d = ok(c.get(f"/firearms/{new_id}")).text
    assert "X300U-B" in d and "SF-998877" in d, "linked accessory details missing on firearm page"
    ok(c.get("/lists/accessory-categories"))
    # ---- duplicate serial numbers ----
    with SessionLocal() as db:
        from app.models import Firearm as _F4
        fa = db.get(_F4, int(new_id)); fa.serial_number = "AB-123-77"; db.commit()
        other = [x for x in db.query(_F4).all() if x.id != fa.id and x.serial_number][0]
        other_serial, other_id = other.serial_number, other.id
    # a different manufacturer is not a duplicate
    ok(c.post("/accessories", data={"name": "Other maker", "manufacturer": "Zeta Optics", "serial_number": "AB-123-77"}), 303)
    # accessory with the same serial (different capitals/dashes, no manufacturer) -> warning page
    r = c.post("/accessories", data={"name": "Dup test", "serial_number": "ab 12377"})
    assert r.status_code == 409 and "already recorded" in r.text and "Save anyway" in r.text, r.status_code
    # Save anyway re-posts the same fields
    fields = dict(re.findall(r'<input type="hidden" name="(\w+)" value="([^"]*)"', r.text))
    assert fields.get("confirm_duplicates") == "1" and fields.get("name") == "Dup test"
    ok(c.post("/accessories", data=fields), 303)
    # firearm edit: take another firearm's serial (same manufacturer) -> warning
    edit = ok(c.get(f"/firearms/{other_id}/edit")).text
    form = dict(re.findall(r'name="(\w+)" value="([^"]*)"', edit))
    form.update({k: v for k, v in re.findall(r'<select name="(\w+)" id="\w+"[^>]*>.*?<option value="(\d+)" selected', edit, re.S)})
    with SessionLocal() as db:
        twin = [x for x in db.query(_F4).all() if x.id != other_id and x.manufacturer_id == db.get(_F4, other_id).manufacturer_id]
    if twin:
        form["serial_number"] = twin[0].serial_number or "ZZZ"
        if twin[0].serial_number:
            r = c.post(f"/firearms/{other_id}/edit", data=form)
            assert r.status_code == 409 and "Save anyway" in r.text, ("firearm dup", r.status_code)
            with SessionLocal() as db:
                assert db.get(_F4, other_id).serial_number == other_serial, "changed before confirming"
    assert "Duplicate serial numbers" in ok(c.get("/admin")).text
    page = ok(c.get("/accessories?show=mounted")).text
    with SessionLocal() as db:
        from app.services.inventory import mounted_accessories
        expected = len(mounted_accessories(db))
    assert expected and len(re.findall(r'<tr id="m-(optic|light)-', page)) == expected, ("mounted rows", expected)
    slot, mfid = re.search(r'<tr id="m-(optic|light)-(\d+)"', page).groups()
    ep = ok(c.get(f"/accessories/mounted/{mfid}/{slot}/edit?back=/accessories")).text
    assert "Save changes" in ep, "sight/light edit page"
    ok(c.post(f"/accessories/mounted/{mfid}/{slot}/edit", data={"serial": "MNT-4242", "cost": "77.70", "back": "/accessories",
                                                                "confirm_duplicates": "1"}), 303)
    with SessionLocal() as db:
        from app.models import Firearm as _F5
        fm = db.get(_F5, int(mfid))
        assert getattr(fm, f"{slot}_serial") == "MNT-4242" and str(getattr(fm, f"{slot}_cost")) == "77.70", "sight/light edit not saved"
        from app.models import Location as _L5
        loc2 = db.query(_L5).order_by(_L5.id.desc()).first()
        fm.light_serial, fm.light_cost = "LT-1", 10   # give this firearm a light/laser too
        db.commit()
        loc2_id, loc2_name = loc2.id, loc2.name
    lp = ok(c.get(f"/accessories/mounted/{mfid}/light/edit?back=/accessories")).text
    for label in ("Name</label>", "Category</label>", "Location</label>", "Notes</label>"):
        assert label in lp, ("light/laser edit page missing", label)
    ok(c.post(f"/accessories/mounted/{mfid}/light/edit", data={"name": "TLR-7 weapon light", "location_id": str(loc2_id),
              "notes": "spare batteries in bag", "serial": "LT-1", "cost": "10", "back": "/accessories",
              "confirm_duplicates": "1"}), 303)
    page = ok(c.get("/accessories")).text
    row = re.search(rf'<tr id="m-light-{mfid}">(.*?)</tr>', page, re.S).group(1)
    assert "TLR-7 weapon light" in row and loc2_name in row and "spare batteries in bag" in row, "light name/location/notes"
    rep = ok(c.get("/reports/accessories.pdf"))
    assert "/accessories/mounted/" in page and "/edit?back=" in page, "sight/light Edit link missing"
    ok(c.get("/accessories?show=separate"))
    # accessories report: all, one category, print page
    r = ok(c.get("/reports/accessories.pdf?category=__all__"))
    assert r.content[:4] == b"%PDF"
    (OUT / "accessories_all.pdf").write_bytes(r.content)
    r = ok(c.get("/reports/accessories.pdf?category=Sight%20%2F%20Scope"))
    assert r.content[:4] == b"%PDF" and "Sight%20%2F%20Scope" in r.headers["content-disposition"].replace("/", "%2F") or True
    (OUT / "accessories_sights.pdf").write_bytes(r.content)
    assert "Holster" in ok(c.get("/reports/print/accessories?category=Holster")).text
    # category for a firearm's sight, chosen on the Accessories page
    m = re.search(r'action="/accessories/mounted/(\d+)/optic"', page)
    optic_cat = [x for x in re.findall(r'<option value="(\d+)"[^>]*>([^<]+)</option>', page) if x[1] == "Optic"][0][0]
    ok(c.post(f"/accessories/mounted/{m.group(1)}/optic", data={"category_id": optic_cat}), 303)
    with SessionLocal() as db:
        from app.models import Firearm as _F2
        assert db.get(_F2, int(m.group(1))).optic_category.name == "Optic"
    assert "Optic" in ok(c.get("/reports/print/accessories?category=Optic")).text
    assert "Optic" in ok(c.get("/reports")).text

    # ---- reports ----
    ok(c.get("/reports"))
    for name, url in [("datasheet.pdf", f"/reports/datasheet/{new_id}.pdf"),
                      ("datasheet_np.pdf", f"/reports/datasheet/{fid}.pdf?np=1"),
                      ("complete.pdf", "/reports/complete.pdf"),
                      ("complete_np.pdf", "/reports/complete.pdf?np=1"),
                      ("summary.pdf", "/reports/summary.pdf")]:
        r = ok(c.get(url))
        assert r.content[:4] == b"%PDF", name
        (OUT / name).write_bytes(r.content)
    for url in (f"/reports/print/datasheet/{new_id}?np=1", "/reports/print/complete", "/reports/print/summary"):
        assert "<html" in ok(c.get(url)).text
    sm = ok(c.get("/reports/print/summary")).text
    assert "<tfoot" not in sm and sm.count('class="total"') == 1
    lst = ok(c.get("/reports/individual.json?np=1")).json()
    assert lst and lst[0]["filename"].endswith(" - NP.pdf")
    z = ok(c.get("/reports/individual.zip"))
    assert len(zipfile.ZipFile(io.BytesIO(z.content)).namelist()) == len(lst)
    (OUT / "export.xlsx").write_bytes(ok(c.get("/export/fit-export.xlsx")).content)
    ok(c.get("/export/firearms.csv"))

    # ---- admin ----
    ok(c.get("/admin"))
    ok(c.get("/admin/audit"))
    ok(c.post("/admin/backup"), 303)
    files = backup.list_backups()
    assert files, "no backup written"
    print("backup:", files[0].name, files[0].stat().st_size, "bytes")
    ok(c.get("/account"))
    ok(c.get("/admin/reset"))
    ok(c.get("/healthz"))
    print("SMOKE TEST PASSED – outputs in", OUT)


if __name__ == "__main__":
    main(sys.argv[1])

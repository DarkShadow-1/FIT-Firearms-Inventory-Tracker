"""Round-trip test for transfer files. Run after tests/smoke_test.py (which fills the database).

    python tests/transfer_test.py
"""
import hashlib
import io
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from csrf_client import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app.config import settings  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Firearm  # noqa: E402
from app.services import transfer  # noqa: E402


def ok(r, code=200):
    assert r.status_code == code, f"{r.request.method} {r.request.url} -> {r.status_code}\n{r.text[:1500]}"
    return r


def snapshot():
    with SessionLocal() as db:
        tables = {t.name: sorted((tuple(sorted(r._mapping.items())) for r in db.execute(select(t))),
                                 key=repr)
                  for t in transfer._tables()}
        serials = sorted(f.serial_number or "" for f in db.scalars(select(Firearm)).unique())
    from app.services import media as media_svc
    files = [p for p in settings.media_dir.rglob("*") if p.is_file()]
    if media_svc.encryption_on():   # stored encrypted; compare what's inside
        unenc = [p.name for p in files if not media_svc.is_encrypted(p)]
        assert not unenc, f"photos/documents not encrypted: {unenc[:5]}"
    media = {p.relative_to(settings.media_dir).as_posix(): hashlib.sha256(media_svc.read_file(p)).hexdigest()
             for p in files}
    return tables, serials, media


def flashes(html):
    return re.findall(r'<div class="flash (\w*)">(.*?)</div>', html, re.S)


def main():
    c = TestClient(app, follow_redirects=False)
    ok(c.post("/login", data={"username": "dave", "password": "correct-horse", "next": "/"}), 303)
    ok(c.get("/admin/transfer"))

    before = snapshot()
    n_fa = len(before[0]["firearms"])
    assert n_fa and before[2], "run smoke_test.py first (needs firearms and photos)"
    print(f"before: {n_fa} firearms, {len(before[0]['photos'])} photos, {len(before[2])} media files")

    # ---- export ----
    bad = c.post("/admin/transfer/export", data={"password": "short", "confirm": "short"})
    assert bad.status_code == 400 and "8 characters" in bad.json()["error"]
    r = ok(c.post("/admin/transfer/export", data={"password": "transfer-pass-1", "confirm": "transfer-pass-1"}))
    blob = r.content
    assert blob[:4] == b"FITX" and "FIT-transfer-" in r.headers["content-disposition"]
    print(f"exported {len(blob) / 1048576:.2f} MB")

    # ---- change this copy so the import has something to undo ----
    with SessionLocal() as db:
        victim = db.scalars(select(Firearm)).unique().first()
        db.delete(victim)
        db.commit()
    from app.services import media as media_svc
    media_svc.write_file(settings.media_dir / "photos" / "stray.jpg", b"junk")
    assert snapshot() != before

    # ---- wrong password / damaged file / not a FIT file ----
    for data, pw, expect in [(blob, "wrong-password", "Wrong password"),
                             (blob[: len(blob) // 2], "transfer-pass-1", "incomplete"),
                             (b"hello world, not a fit file", "x", "not a FIT transfer file")]:
        r = ok(c.post("/admin/transfer/import", data={"password": pw},
                      files={"file": ("t.fit", data, "application/octet-stream")}), 303)
        assert r.headers["location"] == "/admin/transfer"
        msg = flashes(ok(c.get("/admin/transfer")).text)
        assert any(expect in m for _, m in msg), (expect, msg)
    print("wrong password / truncated / foreign file: rejected")

    # ---- newer format refused ----
    import json
    import zipfile
    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w") as z:
        z.writestr("data.json", json.dumps({"meta": {"format": 99, "app_version": "9.0.0"}, "tables": {}}))
    payload.seek(0)
    enc = io.BytesIO()
    transfer.encrypt_stream(payload, enc, "transfer-pass-1")
    ok(c.post("/admin/transfer/import", data={"password": "transfer-pass-1"},
              files={"file": ("new.fit", enc.getvalue(), "application/octet-stream")}), 303)
    msg = flashes(ok(c.get("/admin/transfer")).text)
    assert any("newer than this copy" in m for _, m in msg), msg
    print("newer-format file: refused with update message")

    # ---- real import ----
    r = ok(c.post("/admin/transfer/import", data={"password": "transfer-pass-1"},
                  files={"file": ("t.fit", blob, "application/octet-stream")}), 303)
    prev_url = r.headers["location"]
    page = ok(c.get(prev_url)).text
    assert "Replace this copy" in page and str(n_fa) in page
    ok(c.post(prev_url, data={"confirm": "replace"}), 303)       # wrong word: nothing happens
    assert snapshot() != before
    r = ok(c.post(prev_url, data={"confirm": "REPLACE"}), 303)
    assert r.headers["location"] == "/", r.headers
    after = snapshot()
    assert after[0] == before[0], "database rows differ after import"
    assert after[1] == before[1], "serial numbers differ"
    assert after[2] == before[2], "photos/documents differ"
    print("import: every row, serial number and media file identical to the export")

    # ---- the copy still works: new records get fresh ids ----
    with SessionLocal() as db:
        from app.lookups import get_or_create
        from app.models import Manufacturer
        m = get_or_create(db, Manufacturer, "After Import Arms")
        from app.services.inventory import next_record_number
        db.add(Firearm(record_number=next_record_number(db), model="X", manufacturer_id=m.id))
        db.commit()
    ok(c.get("/firearms"))
    ok(c.get("/"))

    # ---- command line ----
    from app.services import backup as _b  # noqa: F401
    out = settings.backup_dir / "cli-test.fit"
    with SessionLocal() as db:
        transfer.export_file(db, "cli-pass-123", out)
        tok = "clitest01"
        meta = transfer.open_file(out, "cli-pass-123", tok)
        transfer.apply(db, tok, make_backup=False)
    assert meta["counts"]["firearms"] == n_fa + 1
    out.unlink()
    print("command-line export/import functions: ok")
    print("TRANSFER TEST PASSED")


if __name__ == "__main__":
    main()

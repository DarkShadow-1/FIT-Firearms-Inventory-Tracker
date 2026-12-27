"""`FIT.exe --selftest`: exercise the packaged desktop app end to end (no window needed).

Used by the Windows build on GitHub to check the real FIT.exe before it is published.
"""
import io
import json
import sys
import time
import zipfile
from pathlib import Path


def run(server, cfg, skip=()) -> int:
    """skip: words; a check whose name contains one is reported as SKIP (e.g. no PDF engine yet on Android)."""
    import faulthandler
    faulthandler.cancel_dump_traceback_later()
    from app import __version__
    from app.db import SessionLocal
    from app.models import Firearm
    from app.services import backup, importer, pdf, transfer

    results = []

    def check(name, fn):
        t = time.time()
        if any(w.lower() in name.lower() for w in skip):
            results.append((None, name, "skipped on this edition", 0.0))
            return
        try:
            detail = fn()
            results.append((True, name, detail, time.time() - t))
        except Exception as exc:  # noqa: BLE001
            results.append((False, name, f"{type(exc).__name__}: {exc}", time.time() - t))

    def get(path):
        return server.fetch(path)

    def page(path, must):
        html = get(path).decode("utf-8")
        assert must in html, f"{path}: '{must}' not found"
        return f"{len(html):,} bytes"

    def enc():
        import os
        from app.db import database_encryption
        state = database_encryption()
        assert state.startswith("on"), f"database encryption is {state}"
        raw = (Path(os.environ["DATABASE_URL"].replace("sqlite:///", ""))).read_bytes()[:16]
        assert not raw.startswith(b"SQLite format 3"), "fit.db is a plain SQLite file"
        return state

    check("Database encryption", enc)
    check("PDF engine (Edge/Chrome)", pdf.find_browser)

    def do_import():
        example = Path(__file__).resolve().parent.parent / "app" / "assets" / "FIT Example Spreadsheet.xlsx"
        if not example.exists():  # packaged layout
            example = Path(sys._MEIPASS) / "app" / "assets" / "FIT Example Spreadsheet.xlsx"
        with SessionLocal() as db:
            if db.query(Firearm).count():
                backup.reset_database(db)
            tok = importer.stage(example.name, example.read_bytes())
            importer.preview(db, tok)
            res = importer.commit(db, tok, {})
        assert res["created"] >= 1
        return f"{res['created']} firearms from the example spreadsheet"

    check("Import example spreadsheet", do_import)
    check("Dashboard", lambda: page("/", "Total firearms"))
    check("Firearms list", lambda: page("/firearms", "Firearms"))
    check("Add form", lambda: page("/firearms/new", "Light / Laser"))
    check("Reports page", lambda: page("/reports", "Complete Inventory PDF Datasheet"))
    check("Lists", lambda: page("/lists/thread-sizes", "1/2x28"))
    check("Admin", lambda: page("/admin", "Back up now"))
    check("Help", lambda: page("/help", "Search help"))

    def first_id():
        with SessionLocal() as db:
            return db.query(Firearm).first().id

    def photo_enc():
        from PIL import Image
        from app.services import media
        img = Image.new("RGB", (1200, 900), (180, 40, 40))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=90)
        with SessionLocal() as db:
            f = db.get(Firearm, first_id())
            p = media.save_photo(f, "selftest.jpg", buf.getvalue())
            p.datasheet_slot = 1
            db.add(p)
            db.commit()
            paths = [media.abs_path(x) for x in (p.path, p.display_path, p.thumb_path)]
            d = media.save_document(f, "selftest.txt", b"FIT self-test document", "other")
            db.add(d)
            db.commit()
            paths.append(media.abs_path(d.path))
            urls = [f"/media/{p.thumb_path}", f"/firearms/{f.id}/documents/{d.id}"]
        assert all(media.is_encrypted(x) for x in paths), "a photo or document is not encrypted on disk"
        assert all(b"selftest" not in x.read_bytes() and b"JFIF" not in x.read_bytes() for x in paths), \
            "readable content in a stored file"
        assert get(urls[0])[:2] == b"\xff\xd8", "photo not served decrypted"
        assert get(urls[1]) == b"FIT self-test document", "document not served decrypted"
        return f"{len(paths)} files encrypted on disk, served decrypted"

    def photo_in_pdf():
        data = get(f"/reports/datasheet/{first_id()}.pdf")
        assert data[:4] == b"%PDF" and b"/Image" in data, "the photo is missing from the datasheet PDF"
        return f"{len(data):,} bytes, photo included"

    def heic_photo():
        # An iPhone photo: read with pi-heif and stored as JPEG (tests/fixtures/sample.heic).
        import base64
        from app.services import media
        with SessionLocal() as db:
            f = db.get(Firearm, first_id())
            p = media.save_photo(f, "selftest.heic", base64.b64decode(_SAMPLE_HEIC))
            db.add(p)
            db.commit()
            full = media.abs_path(p.path)
        assert full.suffix == ".jpg", "HEIC photo was not converted to JPEG"
        assert media.read_file(full)[:2] == b"\xff\xd8", "stored HEIC photo is not a JPEG"
        return "HEIC photo read and stored as JPEG"

    check("Photo and document encryption", photo_enc)
    check("iPhone (HEIC) photo", heic_photo)
    check("Encrypted photo in datasheet PDF", photo_in_pdf)

    def pdf_ok(path, pages_hint=""):
        data = get(path)
        assert data[:4] == b"%PDF", f"{path} is not a PDF"
        return f"{len(data):,} bytes {pages_hint}".strip()

    check("Datasheet PDF", lambda: pdf_ok(f"/reports/datasheet/{first_id()}.pdf"))
    check("Datasheet PDF (no prices)", lambda: pdf_ok(f"/reports/datasheet/{first_id()}.pdf?np=1"))
    check("Complete inventory PDF", lambda: pdf_ok("/reports/complete.pdf"))
    check("Summary PDF", lambda: pdf_ok("/reports/summary.pdf"))

    def zip_ok():
        z = zipfile.ZipFile(io.BytesIO(get("/reports/individual.zip")))
        assert z.namelist()
        return f"{len(z.namelist())} PDFs"

    check("Individual datasheets ZIP", zip_ok)
    check("Print page", lambda: page(f"/reports/print/datasheet/{first_id()}", "Record Number"))
    check("Excel export", lambda: f"{len(get('/export/fit-export.xlsx')):,} bytes")
    check("Example spreadsheet download", lambda: f"{len(get('/import/example.xlsx')):,} bytes")

    def do_backup():
        p = backup.run_backup("self-test")
        assert p.exists() and p.suffix == ".fit"
        return f"{p.name} ({p.stat().st_size:,} bytes) in {p.parent}"

    check("Backup (.fit)", do_backup)

    def round_trip():
        tmp = Path(cfg.path.parent) / "selftest.fit"
        with SessionLocal() as db:
            before = db.query(Firearm).count()
            transfer.export_file(db, "selftest-password", tmp)
            tok = "selftest01"
            transfer.open_file(tmp, "selftest-password", tok)
            transfer.apply(db, tok, make_backup=False)
            after = db.query(Firearm).count()
        tmp.unlink(missing_ok=True)
        assert before == after, (before, after)
        return f"{after} firearms out and back"

    check("Transfer export/import", round_trip)

    def secrets_store():
        import os
        where = os.environ.get("FIT_KEY_STORE", "?")
        try:
            import keyring
            backend = type(keyring.get_keyring()).__name__
        except Exception as exc:  # noqa: BLE001
            backend = f"none ({exc})"
        if os.environ.get("FIT_EXPECT_KEY_STORE") and where != os.environ["FIT_EXPECT_KEY_STORE"]:
            raise AssertionError(f"keys kept in '{where}', expected '{os.environ['FIT_EXPECT_KEY_STORE']}' ({backend})")
        return ("system keyring" if where == "store" else "secrets.json (no keyring)" if where == "file"
                else where) + f" – {backend}"

    check("Secret storage", secrets_store)

    ok = all(r[0] is not False for r in results)
    lines = [f"FIT {__version__} desktop self-test"]
    for passed, name, detail, secs in results:
        lines.append(f"  [{'SKIP' if passed is None else 'PASS' if passed else 'FAIL'}] {name:32s} {secs:5.1f}s  {detail}")
    lines.append("RESULT: " + ("PASSED" if ok else "FAILED"))
    report = "\n".join(lines)
    (Path(cfg.path.parent) / "selftest.txt").write_text(report, encoding="utf-8")
    if sys.stdout:
        print("\n" + report)
    (Path(cfg.path.parent) / "selftest.json").write_text(json.dumps(
        [{"ok": r[0], "name": r[1], "detail": str(r[2])} for r in results], indent=1))
    return 0 if ok else 1


# 640x480 HEIC test photo (same as tests/fixtures/sample.heic)
_SAMPLE_HEIC = (
    "AAAAHGZ0eXBoZWljAAAAAG1pZjFoZWljbWlhZgAAAVdtZXRhAAAAAAAAACFoZGxyAAAAAAAAAABwaWN0AAAAAAAAAAAAAAAAAAAA"
    "ACJpbG9jAAAAAERAAAEAAQAAAAABewABAAAAAAAABdcAAAAjaWluZgAAAAAAAQAAABVpbmZlAgAAAAABAABodmMxAAAAAA5waXRt"
    "AAAAAAABAAAA12lwcnAAAAC4aXBjbwAAAHlodmNDAQNwAAAAkAAAAAAAWvAA/P34+AAADwNgAAEAGEABDAH//wNwAAADAJAAAAMA"
    "AAMAWroCQGEAAQAsQgEBA3AAAAMAkAAAAwAAAwBaoAUCAeFlupJKa5uAhoMCAAADADIAAAMAAhBiAAEAB0QBwXKwYkAAAAATY29s"
    "cm5jbHgAAQANAAaAAAAAFGlzcGUAAAAAAAACgAAAAeAAAAAQcGl4aQAAAAADCAgIAAAAF2lwbWEAAAAAAAAAAQABBIECAwQAAAXf"
    "bWRhdAAABdMoAa8GMQLoGCID4HANgaAzPAA5vNF7RvVzHVymjHsvlO4cSBoWfH/jHzMy39x3J91qlYHitOwHMoPJfgrPE9JTTSNQ"
    "y/RYMj9LhZtpTK/mf9F6feBWF/Vfx/1P+z3Zy/YNbrok+H5yLAEUxguWva+rapRDPqrN+sgu1dae0M3Rb2I6ENdo72SUjinnhgxQ"
    "5u/om8AKZif/dMbu7rJ0Ir+iNfxT5IBy9v9D/Z8QTv7sXnu80ud3vgivyljGmSHeP3K+q9n5H2WFVvfo7R4138A/tftfjOmOTmJz"
    "Mbv+u/2Ef0oS34Fiewra6fmIIVacsVG9IPv0ojJo3uNAEvfTNoh40+H7t7fs75qJkPqvtdAp3HeH5d5bnZuJhTP0Imi6KVZC7M1z"
    "P5Jgo0Lwk84Mlbypi0xi9DR9vj/h6LZF7qHVgcDP/hZ9oQ1n4DbCRx+oV5o5o2CCD2Bn5Cr/pN9NQ8zXztrotIYqOBXshoM5ZyeR"
    "XWQn4XSLtCveeg23h8kyY4c7cFyvUWlA9ttReWejXJRxRteRtTRF9zguxzMSPt9SArhucBa0kBRkzDju6qfvkd8uPeeuuj0GAICm"
    "ClgiYXwR1kuSXdDfE4XPcIeeecemeVUz5av7aXcATWzLa46RMxYFJVsdqpDNPvLXLXaSEb++OjFigmeLHLbqnsMLjz3UshCdu2z2"
    "75pligigR0tW0rPiakX5H2WHciTachaDw3r6jLE7R5FdZCfhdLDvXnbiA/CvcuvJQ3wxWj4oVfvnTH3RN+AekSkNOCKmlnUV8som"
    "FvCWJb135WUci+G9fUZYndfGMa6Sn26XNtB0REakM/BTn+Lyq2jO4BDE8Ou4TbjPL6a6Zu5la6H5CfJYvBfw3K66nf2sgZ15UBsQ"
    "e96x0RW/4nn6ldNbcmYvj1iMhbEYyn9L7Tr2kcs8+aZYoIoEcsErVVhPyjWWfyHQpuDFVMDsCBsXpFBc1N7gHmp7Qq52z6dxZ1jZ"
    "i5UtTMhQcBQ5anDLp7oA9cF+d212rm0joh+jm0rITCd2BrYMNyxJPO/VooJYfgCNL466jSGpGzOW7uHKsza+pPoqFXQIAudfiaaj"
    "bBPUQUOy7bTEDF/qe9XMc+1HhObbLhwDw3r6jLE8p4CFTG27JRnqFUtNkheILGGt5TpKDNzsEKHWvEvT1apO2O1zF00sf6nvVzHP"
    "tTYQFwyVLwk879Wiglj9+m0m7fJwK6fRKPXZW6dxvLh260hvc77il1u1Q49OsTIjIb18pV5SF8dckOlAN97FznOypCg3b1fvZXeO"
    "rNIiOLa75sVXHF6sqGCsNidC9hYP981HB5IWzr9ol1A1Auz0Ktn9Y7rhRokE8TLra6OsXPvAVBls1fB+6ikFdqydV0oTw5tTV57G"
    "ClgEVmufyxa69iyoePcH1P1LNEaiF3z8UljJEe+faviBLTXaNWBzqPBlMunwoOzvR6t8MmCkzU3fJJkxw524Mb9242n40cTbtJNq"
    "vGu/P9Dqx8Bmg0H8T+afHlIu2NacjRu2omzOksn9jWRAw8GZ/YuH1pCIhRfP0OHs91D2f4uUJg8+wR+h+aCEnOmsvvEl7MJoBRn5"
    "K0OXPPclQ2CXHmD5+HeBuwN8HvPXXR6DAdoN1Ap+d3EH2ktWvgZ8jBx/f+8e76PD6THrCZbifDzNiLZDVE0hS7D+9L+CJ4INTpXt"
    "LFfqV01tyZjCTLKvOD16Z5z3CK3XT1v1sY5k7E6RVaDAAL70X+2pQoAAAAMAAAMAAAMAAAMAAAMAAAMAAAMAAAMAPmAAAAMBQgAA"
    "AwAAAwAAAwAAAwAAAwAAAwAAAwAAAwAC6gAAFMAAAAMAAAMAAAMAAAMAAAMAAAMAAAMAAMOAAABWgAAAAwAAAwAAAwAAAwAAAwAA"
    "AwAAAwD+gAAAyQAAAwAAAwAAAwAAAwAAAwAAAwAAAwAbUAABQgAAAwAAAwAAAwAAAwAAAwAAAwAAAwEpAMUAAAMAAAMAAAMACyg="
)

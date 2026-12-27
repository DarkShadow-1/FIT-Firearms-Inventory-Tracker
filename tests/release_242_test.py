"""2.4.2: iPhone (HEIC) photos are read with pi-heif and stored as JPEG; license files are present.
Run:  python tests/release_242_test.py"""
import io
import os
import sys
import tempfile
from pathlib import Path

tmp = tempfile.mkdtemp(prefix="fit-242-")
os.environ.update({
    "DATABASE_URL": f"sqlite:///{tmp}/fit.db", "FIT_EDITION": "docker",
    "FIT_SESSION_SECRET": "s" * 40, "FIT_ENCRYPTION_KEY": "k" * 40,
    "FIT_DATA_DIR": f"{tmp}/data", "FIT_BACKUP_DIR": f"{tmp}/bk", "FIT_BACKUPS_ENABLED": "false",
})
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from PIL import Image  # noqa: E402

from app.db import SessionLocal, init_database  # noqa: E402
init_database()
from app.models import Firearm  # noqa: E402
from app.services import media  # noqa: E402

fails = []


def ok(cond, msg):
    print(("  PASS " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)


import importlib.util  # noqa: E402
ok(importlib.util.find_spec("pi_heif") is not None, "pi-heif is installed")
ok(importlib.util.find_spec("pillow_heif") is None, "pillow-heif (GPL builds) is not installed")

data = (ROOT / "tests/fixtures/sample.heic").read_bytes()
with SessionLocal() as db:
    f = Firearm(record_number="H-1", model="HEIC test")
    db.add(f)
    db.commit()
    p = media.save_photo(f, "IMG_0001.HEIC", data)
    db.add(p)
    db.commit()
    full, thumb = media.abs_path(p.path), media.abs_path(p.thumb_path)
ok(full.suffix == ".jpg", "HEIC photo stored as .jpg")
img = Image.open(io.BytesIO(media.read_file(full)))
ok(img.format == "JPEG" and img.size == (640, 480), f"stored photo is a 640x480 JPEG ({img.format} {img.size})")
r, g, b = img.getpixel((300, 300))
ok(r > 170 and g < 80 and b < 80, f"colours kept (got {(r, g, b)})")
ok(media.read_file(thumb)[:2] == b"\xff\xd8", "thumbnail made")

lic = (ROOT / "LICENSE").read_text(encoding="utf-8")
ok(lic.startswith("MIT License") and "DarkShadow-1" in lic, "LICENSE is the MIT License")
tpl = (ROOT / "THIRD_PARTY_LICENSES.txt").read_text(encoding="utf-8")
ok("pi-heif" in tpl or "pi_heif" in tpl, "THIRD_PARTY_LICENSES.txt lists pi-heif")
ok("pillow_heif " not in tpl and "pillow-heif " not in tpl, "THIRD_PARTY_LICENSES.txt no longer lists pillow-heif")

print("\nALL PASSED" if not fails else f"\n{len(fails)} FAILED")
sys.exit(1 if fails else 0)

"""Photo and document storage.

Every stored file (originals, display copies, thumbnails and documents) is encrypted at rest with
AES-256-GCM when a media key is set (all editions from FIT 2.1): MAGIC + 12-byte nonce + ciphertext.
Always read and write them with read_file() / write_file(), never directly.
"""
import logging
import os
import re
import shutil
import struct
import uuid
from io import BytesIO
from pathlib import Path
from typing import Optional

from PIL import Image, ImageOps

from ..config import settings
from ..models import Document, Firearm, Photo

try:  # iPhone photos (HEIC). Every edition ships pi-heif; the Android test build does not have it yet.
    from pi_heif import register_heif_opener
    register_heif_opener()
    HEIC_SUPPORTED = True
except ImportError:
    HEIC_SUPPORTED = False

PHOTO_EXTS = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".gif", ".bmp", ".tif", ".tiff"}
DISPLAY_MAX = 1600
THUMB_MAX = 320


log = logging.getLogger("fit.media")

GPS_IFD = 0x8825          # EXIF: GPS location block
ORIENTATION = 0x0112


class PhotoError(ValueError):
    pass


class MediaLocked(RuntimeError):
    """The file is encrypted with a key this copy of FIT doesn't have."""


# ---------------------------------------------------------------- encryption at rest
MAGIC = b"FITM\x01"
_aes_cache: dict = {}


def _aes():
    key = settings.media_key
    if not key:
        return None
    if key not in _aes_cache:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        _aes_cache.clear()
        _aes_cache[key] = AESGCM(key)
    return _aes_cache[key]


def encryption_on() -> bool:
    return _aes() is not None


def encrypt_bytes(data: bytes) -> bytes:
    aes = _aes()
    if aes is None:
        return data
    nonce = os.urandom(12)
    return MAGIC + nonce + aes.encrypt(nonce, data, MAGIC)


def decrypt_bytes(blob: bytes) -> bytes:
    if not blob.startswith(MAGIC):
        return blob                       # not encrypted (older file, or encryption off)
    aes = _aes()
    if aes is None:
        raise MediaLocked("this file is encrypted, and this copy of FIT has no key for it")
    from cryptography.exceptions import InvalidTag
    try:
        return aes.decrypt(blob[len(MAGIC):len(MAGIC) + 12], blob[len(MAGIC) + 12:], MAGIC)
    except InvalidTag:
        raise MediaLocked("this file is encrypted with a different key") from None


def is_encrypted(path: Path) -> bool:
    try:
        with open(path, "rb") as f:
            return f.read(len(MAGIC)) == MAGIC
    except OSError:
        return False


def read_file(path: Path) -> bytes:
    """The plain contents of a stored photo or document."""
    return decrypt_bytes(Path(path).read_bytes())


def write_file(path: Path, data: bytes) -> None:
    """Store `data` (encrypted when encryption is on). Written to a temporary file first."""
    path = Path(path)
    tmp = path.with_name(path.name + ".writing")
    tmp.write_bytes(encrypt_bytes(data))
    os.replace(tmp, path)


def save_image(img, path: Path, fmt: str, **kw) -> None:
    buf = BytesIO()
    img.save(buf, fmt, **kw)
    write_file(path, buf.getvalue())


def open_image(path: Path):
    return Image.open(BytesIO(read_file(path)))


def encrypt_all_media() -> int:
    """Encrypt every photo and document file that isn't yet (once after upgrading to 2.1, and after
    a restore that brought in plain files). Each file is checked before it replaces the original.
    Returns how many files were encrypted."""
    if not encryption_on():
        return 0
    done = failed = 0
    for sub in ("photos", "documents", "accessories"):
        root = settings.media_dir / sub
        if not root.exists():
            continue
        for f in root.rglob("*"):
            if not f.is_file() or f.name.endswith((".writing", ".tmp")) or is_encrypted(f):
                continue
            try:
                data = f.read_bytes()
                blob = encrypt_bytes(data)
                if decrypt_bytes(blob) != data:
                    raise RuntimeError("check failed")
                tmp = f.with_name(f.name + ".writing")
                tmp.write_bytes(blob)
                os.replace(tmp, f)
                done += 1
            except Exception as exc:  # noqa: BLE001
                failed += 1
                log.error("Could not encrypt %s: %s", f.name, exc)
    for sub in ("photos", "documents", "accessories"):   # leftovers of an interrupted write
        root = settings.media_dir / sub
        if root.exists():
            for f in root.rglob("*.writing"):
                f.unlink(missing_ok=True)
    if done or failed:
        log.info("Encrypted %d photo/document file(s)%s", done, f"; {failed} failed" if failed else "")
    return done


# ---------------------------------------------------------------- location (GPS) removal
def _exif_has_gps(exif) -> bool:
    try:
        return bool(exif.get_ifd(GPS_IFD)) or GPS_IFD in exif
    except Exception:  # noqa: BLE001
        return GPS_IFD in exif


def _drop_gps(exif) -> None:
    """Remove the GPS block. Pillow caches sub-blocks it has read, so clear that copy too."""
    try:
        exif.get_ifd(GPS_IFD).clear()
    except Exception:  # noqa: BLE001
        pass
    if GPS_IFD in exif:
        del exif[GPS_IFD]
    getattr(exif, "_ifds", {}).pop(GPS_IFD, None)


def _xmp_without_gps(payload: bytes) -> bytes:
    """Remove GPS properties (exif:GPS…) from an XMP packet, both as attributes and as elements."""
    text = payload.decode("utf-8", "replace")
    text = re.sub(r'\s+exif:GPS\w+="[^"]*"', "", text)
    text = re.sub(r"<exif:GPS(\w+)[^>]*/>", "", text)
    text = re.sub(r"<exif:GPS(\w+)[^>]*>.*?</exif:GPS\1>", "", text, flags=re.S)
    return text.encode("utf-8")


def _jpeg_without_gps(data: bytes) -> Optional[bytes]:
    """Lossless: rewrite only the EXIF/XMP segments of a JPEG. None if there was no location in it."""
    if data[:2] != b"\xff\xd8":
        return None
    out, i, changed = [data[:2]], 2, False
    while i + 4 <= len(data):
        if data[i] != 0xFF:
            return None
        marker = data[i + 1]
        if marker == 0xDA:                       # start of scan: the rest is picture data
            out.append(data[i:])
            break
        if 0xD0 <= marker <= 0xD9 or marker == 0x01:
            out.append(data[i:i + 2]); i += 2
            continue
        seg_len = struct.unpack(">H", data[i + 2:i + 4])[0]
        seg = data[i:i + 2 + seg_len]
        payload = seg[4:]
        if marker == 0xE1 and payload.startswith(b"Exif\x00\x00"):
            exif = Image.Exif()
            exif.load(payload[6:])
            if _exif_has_gps(exif):
                _drop_gps(exif)
                new = exif.tobytes()             # b"Exif\0\0" + TIFF data
                if not new.startswith(b"Exif"):
                    new = b"Exif\x00\x00" + new
                seg = b"\xff\xe1" + struct.pack(">H", len(new) + 2) + new
                changed = True
        elif marker == 0xE1 and payload.startswith(b"http://ns.adobe.com/xap/1.0/\x00") and b"exif:GPS" in payload:
            head = b"http://ns.adobe.com/xap/1.0/\x00"
            new = head + _xmp_without_gps(payload[len(head):])
            seg = b"\xff\xe1" + struct.pack(">H", len(new) + 2) + new
            changed = True
        out.append(seg)
        i += 2 + seg_len
    return b"".join(out) if changed else None


def without_gps(data: bytes, ext: str) -> Optional[bytes]:
    """The photo without its location, or None if it had none. Everything else (date taken,
    camera, the picture itself) is kept; JPEGs are not re-compressed."""
    try:
        if ext in (".jpg", ".jpeg"):
            try:
                result = _jpeg_without_gps(data)
                if result is not None:
                    Image.open(BytesIO(result)).load()          # make sure it still opens
                return result
            except Exception:  # noqa: BLE001 – unusual file: fall back to re-saving it
                img = Image.open(BytesIO(data))
                exif = img.getexif()
                if not _exif_has_gps(exif):
                    return None
                _drop_gps(exif)
                buf = BytesIO()
                img.save(buf, "JPEG", quality=95, exif=exif.tobytes())
                return buf.getvalue()
        img = Image.open(BytesIO(data))
        exif = img.getexif()
        xmp_gps = b"exif:GPS" in data
        if not _exif_has_gps(exif) and not xmp_gps:
            return None
        _drop_gps(exif)
        buf = BytesIO()
        fmt = "PNG" if ext == ".png" else (img.format or "PNG")
        img.save(buf, fmt, exif=exif.tobytes())
        return buf.getvalue()
    except Exception as exc:  # noqa: BLE001
        log.warning("Could not check a photo for location data: %s", exc)
        return None


def clean_all_photos(db) -> int:
    """Remove the location from every stored original photo (display copies never had it).
    Returns how many photos were changed."""
    changed = 0
    for p in db.query(Photo).all():
        path = abs_path(p.path)
        if not path.exists():
            continue
        try:
            data = read_file(path)
        except MediaLocked:
            continue
        new = without_gps(data, path.suffix.lower())
        if new is not None:
            write_file(path, new)
            changed += 1
    return changed


def clean_photos_once(db, force: bool = False) -> int:
    """Run clean_all_photos() once per copy of FIT (and again after Transfer/restore: force=True)."""
    from ..models import AppMeta
    flag = db.get(AppMeta, "photos_gps_removed")
    if flag and flag.value == "1" and not force:
        return 0
    n = clean_all_photos(db)
    if flag:
        flag.value = "1"
    else:
        db.add(AppMeta(key="photos_gps_removed", value="1"))
    if n:
        from ..audit import log_event
        log_event(db, "photos-gps", f"Removed the location (GPS) from {n} photo{'s' if n != 1 else ''}")
    db.commit()
    if n:
        log.info("Removed GPS location from %d photos", n)
    return n


def _rel(p: Path) -> str:
    return p.relative_to(settings.media_dir).as_posix()


def abs_path(rel: str) -> Path:
    return settings.media_dir / rel


def save_photo(firearm: Firearm, filename: str, data: bytes) -> Photo:
    rel = _store_photo(settings.media_dir / "photos" / str(firearm.id), filename, data)
    return Photo(firearm_id=firearm.id, original_name=Path(filename).name[:300],
                 path=rel[0], display_path=rel[1], thumb_path=rel[2])


def save_accessory_photo(accessory, filename: str, data: bytes):
    """An accessory's own photo (4.1), stored like a firearm's under media/accessories/<id>/."""
    from ..models import AccessoryPhoto
    rel = _store_photo(settings.media_dir / "accessories" / str(accessory.id), filename, data)
    return AccessoryPhoto(accessory_id=accessory.id, original_name=Path(filename).name[:300],
                          own_path=rel[0], own_display_path=rel[1], own_thumb_path=rel[2])


def save_slot_photo(firearm, slot: str, filename: str, data: bytes):
    """A photo of a firearm's sight/scope or light/laser (4.6)."""
    from ..models import AccessoryPhoto
    rel = _store_photo(settings.media_dir / "accessories" / f"fa{firearm.id}-{slot}", filename, data)
    return AccessoryPhoto(firearm_id=firearm.id, slot=slot, original_name=Path(filename).name[:300],
                          own_path=rel[0], own_display_path=rel[1], own_thumb_path=rel[2])


def delete_own_photo_files(photos) -> None:
    """The files of accessory photos that are their own (not a firearm's photo used as well)."""
    for p in photos:
        if not p.photo_id:
            for rel in (p.own_path, p.own_display_path, p.own_thumb_path):
                if rel:
                    abs_path(rel).unlink(missing_ok=True)


def delete_accessory_media(accessory_id: int) -> None:
    shutil.rmtree(settings.media_dir / "accessories" / str(accessory_id), ignore_errors=True)


def _store_photo(folder: Path, filename: str, data: bytes) -> tuple[str, str, str]:
    ext = Path(filename).suffix.lower()
    if ext not in PHOTO_EXTS:
        raise PhotoError(f"{filename}: not a supported photo type")
    try:
        img = Image.open(BytesIO(data))
        img = ImageOps.exif_transpose(img)
        img.load()
    except Exception as exc:  # noqa: BLE001
        raise PhotoError(f"{filename}: could not read image ({exc})") from exc

    folder.mkdir(parents=True, exist_ok=True)
    key = uuid.uuid4().hex[:12]

    # Keep the original bytes for JPEG/PNG (minus any location); convert everything else to JPEG.
    if ext in (".jpg", ".jpeg", ".png"):
        full = folder / f"{key}{'.jpg' if ext == '.jpeg' else ext}"
        write_file(full, without_gps(data, ext) or data)
    else:
        full = folder / f"{key}.jpg"
        exif = Image.open(BytesIO(data)).getexif()   # keep the date taken etc., not the location
        _drop_gps(exif)
        exif[ORIENTATION] = 1                        # already turned the right way up
        save_image(img.convert("RGB"), full, "JPEG", quality=92, exif=exif.tobytes())

    display, thumb = _write_copies(img, folder, key)
    return _rel(full), _rel(display), _rel(thumb)


# ---------------------------------------------------------------- rotate
_CW = {1: 6, 6: 3, 3: 8, 8: 1, 2: 7, 7: 4, 4: 5, 5: 2}       # EXIF orientation after turning 90° right
_CCW = {v: k for k, v in _CW.items()}


def _jpeg_set_orientation(data: bytes, orientation: int) -> Optional[bytes]:
    """Lossless: change only the EXIF orientation tag of a JPEG (adds an EXIF block if there is none)."""
    if data[:2] != b"\xff\xd8":
        return None
    i = 2
    while i + 4 <= len(data):
        if data[i] != 0xFF:
            return None
        marker = data[i + 1]
        if marker == 0xDA:
            break
        if 0xD0 <= marker <= 0xD9 or marker == 0x01:
            i += 2
            continue
        seg_len = struct.unpack(">H", data[i + 2:i + 4])[0]
        payload = data[i + 4:i + 2 + seg_len]
        if marker == 0xE1 and payload.startswith(b"Exif\x00\x00"):
            exif = Image.Exif()
            exif.load(payload[6:])
            exif[ORIENTATION] = orientation
            new = exif.tobytes()
            if not new.startswith(b"Exif"):
                new = b"Exif\x00\x00" + new
            return data[:i] + b"\xff\xe1" + struct.pack(">H", len(new) + 2) + new + data[i + 2 + seg_len:]
        i += 2 + seg_len
    exif = Image.Exif()
    exif[ORIENTATION] = orientation
    new = exif.tobytes()
    if not new.startswith(b"Exif"):
        new = b"Exif\x00\x00" + new
    return data[:2] + b"\xff\xe1" + struct.pack(">H", len(new) + 2) + new + data[2:]


def _write_copies(img, folder: Path, key: str) -> tuple[Path, Path]:
    rgb = img.convert("RGB")
    display = folder / f"{key}_d.jpg"
    d = rgb.copy()
    d.thumbnail((DISPLAY_MAX, DISPLAY_MAX))
    save_image(d, display, "JPEG", quality=85)
    thumb = folder / f"{key}_t.jpg"
    t = rgb.copy()
    t.thumbnail((THUMB_MAX, THUMB_MAX))
    save_image(t, thumb, "JPEG", quality=80)
    return display, thumb


def rotate_photo(photo: Photo, clockwise: bool) -> None:
    """Turn a photo 90°. JPEG originals keep every pixel (only the 'which way is up' tag changes);
    other originals are re-saved without loss (PNG). New file names, so browsers show the change at once."""
    src = abs_path(photo.path)
    data = read_file(src)
    ext = src.suffix.lower()
    folder = src.parent
    key = uuid.uuid4().hex[:12]
    new_full = folder / f"{key}{ext}"
    done = False
    if ext in (".jpg", ".jpeg"):
        cur = Image.open(BytesIO(data)).getexif().get(ORIENTATION, 1) or 1
        nxt = (_CW if clockwise else _CCW).get(int(cur), 6 if clockwise else 8)
        out = _jpeg_set_orientation(data, nxt)
        if out is not None:
            Image.open(BytesIO(out)).load()
            write_file(new_full, out)
            done = True
    if not done:
        img = ImageOps.exif_transpose(Image.open(BytesIO(data)))
        img = img.transpose(Image.Transpose.ROTATE_270 if clockwise else Image.Transpose.ROTATE_90)
        if ext == ".png":
            save_image(img, new_full, "PNG")
        else:
            new_full = folder / f"{key}.jpg"
            save_image(img.convert("RGB"), new_full, "JPEG", quality=95)
    img = ImageOps.exif_transpose(open_image(new_full))
    display, thumb = _write_copies(img, folder, key)
    old = (photo.path, photo.display_path, photo.thumb_path)
    photo.path, photo.display_path, photo.thumb_path = _rel(new_full), _rel(display), _rel(thumb)
    for rel in old:
        abs_path(rel).unlink(missing_ok=True)


def delete_photo_files(photo: Photo) -> None:
    for rel in (photo.path, photo.display_path, photo.thumb_path):
        abs_path(rel).unlink(missing_ok=True)


def save_document(firearm: Firearm, filename: str, data: bytes, kind: str) -> Document:
    folder = settings.media_dir / "documents" / str(firearm.id)
    folder.mkdir(parents=True, exist_ok=True)
    ext = Path(filename).suffix.lower()[:10]
    target = folder / f"{uuid.uuid4().hex[:12]}{ext}"
    write_file(target, data)
    return Document(firearm_id=firearm.id, kind=kind, original_name=Path(filename).name[:300],
                    path=_rel(target))


def delete_firearm_media(firearm_id: int) -> None:
    for sub in ("photos", "documents"):
        shutil.rmtree(settings.media_dir / sub / str(firearm_id), ignore_errors=True)


def wipe_all_media() -> None:
    for sub in ("photos", "documents", "accessories"):
        shutil.rmtree(settings.media_dir / sub, ignore_errors=True)
        (settings.media_dir / sub).mkdir(parents=True, exist_ok=True)

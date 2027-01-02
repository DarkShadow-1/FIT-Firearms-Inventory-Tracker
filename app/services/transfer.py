"""Portable transfer file (.fit): move a complete inventory between FIT copies.

Works between any editions (Docker, Windows, Mac, Linux, Android) because the
data is stored as plain JSON, not as a database dump.

File layout
-----------
    b"FITX" + version byte (1)
    salt (16 bytes)            – for scrypt(password)
    nonce prefix (8 bytes)
    chunks: [4-byte big-endian length][AES-256-GCM ciphertext]...
        nonce = prefix + 4-byte chunk counter
        associated data = b"more" for every chunk except the last, which uses b"last"
        (so a cut-off file is detected).

The decrypted payload is a ZIP containing:
    data.json   – {"meta": {...}, "tables": {table: [rows...]}}
    media/...   – photos/ and documents/ exactly as stored under the media folder
"""
import json
import os
import shutil
import struct
import tempfile
import zipfile
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import BinaryIO, Optional

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from sqlalchemy import Date, DateTime, Numeric, delete, insert, select, text
from sqlalchemy.orm import Session

from .. import __version__
from ..config import settings
from . import media
from ..models import Base
from . import backup

MAGIC = b"FITX"
FILE_VERSION = 1          # encryption container version
FORMAT_VERSION = 1        # data.json layout version; bump when the data layout changes
CHUNK = 1024 * 1024
EXTENSION = ".fit"

# Everything that makes up the inventory. Logins, the audit log and app settings stay
# with each copy.
TABLES = ["styles", "manufacturers", "finishes", "calibers", "actions", "grip_materials",
          "locations", "sight_types", "optic_manufacturers", "sellers", "optic_models",
          "thread_sizes", "light_manufacturers", "light_models", "accessory_categories",
          "ammo_brands", "ammo_loads", "firearms", "photos", "documents", "accessories", "accessory_photos", "ammo", "work_records", "item_history"]
MEDIA_SUBDIRS = ("photos", "documents", "accessories")


class TransferError(ValueError):
    """A problem with a Transfer file, worded for the person using FIT. `message` is the text to show –
    always one FIT wrote, never an internal error (4.1: shown on the page by that name)."""
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def _tables():
    by_name = Base.metadata.tables
    # sorted_tables is in foreign-key order (parents first)
    return [t for t in Base.metadata.sorted_tables if t.name in TABLES and t.name in by_name]


# ---------------------------------------------------------------------------
# Encryption
# ---------------------------------------------------------------------------
def _key(password: str, salt: bytes) -> bytes:
    return Scrypt(salt=salt, length=32, n=2 ** 15, r=8, p=1).derive(password.encode("utf-8"))


def encrypt_stream(src: BinaryIO, dst: BinaryIO, password: str) -> None:
    salt, prefix = os.urandom(16), os.urandom(8)
    aes = AESGCM(_key(password, salt))
    dst.write(MAGIC + bytes([FILE_VERSION]) + salt + prefix)
    i = 0
    chunk = src.read(CHUNK)
    while True:
        nxt = src.read(CHUNK)
        last = not nxt
        ct = aes.encrypt(prefix + struct.pack(">I", i), chunk, b"last" if last else b"more")
        dst.write(struct.pack(">I", len(ct)) + ct)
        if last:
            break
        chunk, i = nxt, i + 1


def decrypt_stream(src: BinaryIO, dst: BinaryIO, password: str) -> None:
    head = src.read(4 + 1 + 16 + 8)
    if len(head) < 29 or head[:4] != MAGIC:
        raise TransferError("This is not a FIT transfer file.")
    if head[4] > FILE_VERSION:
        raise TransferError("This file was made by a newer version of FIT. Update FIT, then import it.")
    salt, prefix = head[5:21], head[21:29]
    aes = AESGCM(_key(password, salt))
    i, done = 0, False
    while True:
        lb = src.read(4)
        if not lb:
            break
        if done:
            raise TransferError("The file is damaged (extra data after the end).")
        (n,) = struct.unpack(">I", lb)
        ct = src.read(n)
        if len(ct) != n:
            raise TransferError("The file is incomplete – it may not have finished copying.")
        nonce = prefix + struct.pack(">I", i)
        try:
            pt = aes.decrypt(nonce, ct, b"more")
        except InvalidTag:
            try:
                pt = aes.decrypt(nonce, ct, b"last")
                done = True
            except InvalidTag:
                if i == 0:
                    raise TransferError("Wrong password, or the file is damaged.") from None
                raise TransferError("The file is damaged.") from None
        dst.write(pt)
        i += 1
    if not done:
        raise TransferError("The file is incomplete – it may not have finished copying.")


# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------
def _plain(v):
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    if isinstance(v, Decimal):
        return str(v)
    return v


def export_file(db: Session, password: str, out_path: Path) -> dict:
    """Write an encrypted transfer file. Returns the meta block (with counts)."""
    if len(password) < 8:
        raise TransferError("Use a password of at least 8 characters.")
    from ..crypto import can_decrypt, is_unreadable
    raw = db.execute(text("SELECT serial_number, optic_serial, light_serial FROM firearms")).all() \
        + db.execute(text("SELECT serial_number FROM accessories")).all()
    bad = sum(1 for r in raw for v in r if v and not can_decrypt(v))
    if bad:
        raise TransferError(
            f"{bad} serial number(s) can't be read with this copy's encryption key, so they "
            "can't be exported. Fix the encryption key first (see the warning at the top of the page).")
    data: dict = {"tables": {}}
    counts = {}
    for table in _tables():
        rows = [{k: (None if is_unreadable(v) else _plain(v)) for k, v in r._mapping.items()}
                for r in db.execute(select(table).order_by(*table.primary_key.columns))]
        data["tables"][table.name] = rows
        counts[table.name] = len(rows)
    meta = {
        "format": FORMAT_VERSION,
        "app": "FIT – Firearms Inventory Tracker",
        "app_version": __version__,
        "edition": settings.edition,
        "created": datetime.now().astimezone().isoformat(timespec="seconds"),
        "counts": counts,
    }
    data["meta"] = meta

    with tempfile.TemporaryDirectory(dir=settings.data_dir) as tmp:
        zpath = Path(tmp) / "payload.zip"
        with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
            z.writestr("data.json", json.dumps(data, ensure_ascii=False))
            for sub in MEDIA_SUBDIRS:
                root = settings.media_dir / sub
                if not root.exists():
                    continue
                for f in root.rglob("*"):
                    if f.is_file() and not f.name.endswith(".writing"):
                        # decrypted here (the whole transfer file is encrypted with its password);
                        # photos are already compressed, so stored as-is
                        try:
                            plain = media.read_file(f)
                        except media.MediaLocked:
                            raise TransferError(f"{f.name} is encrypted with a key this copy of FIT doesn't have, "
                                                "so it can't be exported.") from None
                        z.writestr(zipfile.ZipInfo.from_file(f, "media/" + f.relative_to(settings.media_dir).as_posix()),
                                   plain, compress_type=zipfile.ZIP_STORED)
        with open(zpath, "rb") as src, open(out_path, "wb") as dst:
            encrypt_stream(src, dst, password)
    return meta


def default_filename() -> str:
    return f"FIT-transfer-{datetime.now():%Y-%m-%d-%H%M}{EXTENSION}"


# ---------------------------------------------------------------------------
# Import
# ---------------------------------------------------------------------------
def _staging(token: str) -> Path:
    if not token.isalnum():
        raise TransferError("Bad import id")
    return settings.import_dir / f"transfer-{token}"


def open_file(src_path: Path, password: str, token: str) -> dict:
    """Decrypt into a private staging folder and return the file's meta block."""
    d = _staging(token)
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    zpath = d / "payload.zip"
    try:
        with open(src_path, "rb") as src, open(zpath, "wb") as dst:
            decrypt_stream(src, dst, password)
        with zipfile.ZipFile(zpath) as z:
            data = json.loads(z.read("data.json"))
    except TransferError:
        shutil.rmtree(d, ignore_errors=True)
        raise
    except (zipfile.BadZipFile, KeyError, json.JSONDecodeError) as exc:
        shutil.rmtree(d, ignore_errors=True)
        import logging
        logging.getLogger("fit.transfer").warning("Transfer file can't be read: %s", exc)
        raise TransferError("The file is damaged – it isn't a complete FIT transfer file.") from exc
    meta = data.get("meta") or {}
    if int(meta.get("format", 0)) > FORMAT_VERSION:
        shutil.rmtree(d, ignore_errors=True)
        raise TransferError(
            f"This file was made by FIT {meta.get('app_version', '?')}, which is newer than this "
            f"copy (FIT {__version__}). Update this copy of FIT, then import the file.")
    (d / "meta.json").write_text(json.dumps(meta))
    return meta


def staged_meta(token: str) -> dict:
    p = _staging(token) / "meta.json"
    if not p.exists():
        raise TransferError("This import has expired – choose the file again.")
    return json.loads(p.read_text())


def discard(token: str) -> None:
    shutil.rmtree(_staging(token), ignore_errors=True)


def _convert(table, row: dict) -> dict:
    out = {}
    for col in table.columns:
        if col.name not in row:
            continue  # column added in a later FIT: leave the default
        v = row[col.name]
        if v is not None:
            if isinstance(col.type, DateTime):
                v = datetime.fromisoformat(v)
            elif isinstance(col.type, Date):
                v = date.fromisoformat(v)
            elif isinstance(col.type, Numeric):
                v = Decimal(v)
        out[col.name] = v
    return out


def _text_to_list(rows: list, field: str, id_field: str, lists: list) -> None:
    """Move a free-text column of older files into a drop-down list (matched without regard to case)."""
    by_name = {c["name"].lower(): c["id"] for c in lists}
    next_id = max([c["id"] for c in lists] or [0]) + 1
    for r in rows:
        name = " ".join(str(r.pop(field, "") or "").split())
        if not name or r.get(id_field) is not None:
            continue
        if name.lower() not in by_name:
            lists.append({"id": next_id, "name": name, "active": True, "sort_order": 0})
            by_name[name.lower()] = next_id
            next_id += 1
        r[id_field] = by_name[name.lower()]


def _upgrade_old_rows(data: dict) -> None:
    """Older files store some list values as text: ammo brand and load (before FIT 4.2), and an
    accessory's category (FIT 1.4 and older)."""
    # before 4.8 accessory categories had no Sight / Light boxes: tick them when the name says so
    from ..lookups import guess_flags
    for r in data["tables"].get("accessory_categories", []):
        if "is_sight" not in r and "is_light" not in r:
            r.update(guess_flags(r.get("name") or ""))
    ammo = data["tables"].get("ammo", [])
    if any("brand" in r or "load" in r for r in ammo):
        _text_to_list(ammo, "brand", "brand_id", data["tables"].setdefault("ammo_brands", []))
        _text_to_list(ammo, "load", "load_id", data["tables"].setdefault("ammo_loads", []))
    acc = data["tables"].get("accessories", [])
    if not any("category" in r and "category_id" not in r for r in acc):
        return
    cats = data["tables"].setdefault("accessory_categories", [])
    by_name = {c["name"].lower(): c["id"] for c in cats}
    next_id = max([c["id"] for c in cats] or [0]) + 1
    for r in acc:
        name = " ".join(str(r.pop("category", "") or "").split())
        if not name:
            continue
        if name.lower() not in by_name:
            cats.append({"id": next_id, "name": name, "active": True, "sort_order": 0})
            by_name[name.lower()] = next_id
            next_id += 1
        r["category_id"] = by_name[name.lower()]





def apply(db: Session, token: str, make_backup: bool = True) -> dict:
    """Replace this copy's inventory with the staged file. Returns the file's meta."""
    d = _staging(token)
    zpath = d / "payload.zip"
    if not zpath.exists():
        raise TransferError("This import has expired – choose the file again.")
    meta = staged_meta(token)
    if make_backup:
        backup.run_backup("before transfer import")

    with zipfile.ZipFile(zpath) as z:
        data = json.loads(z.read("data.json"))
        tables = _tables()
        # 1. Database: one transaction – if anything fails nothing changes.
        try:
            for table in reversed(tables):
                db.execute(delete(table))
            _upgrade_old_rows(data)
            for table in tables:
                rows = [_convert(table, r) for r in data["tables"].get(table.name, [])]
                for i in range(0, len(rows), 500):
                    db.execute(insert(table), rows[i:i + 500])
            from ..audit import log_event
            log_event(db, "transfer-import",
                      f"Imported transfer file from FIT {meta.get('app_version')} "
                      f"({meta.get('edition')}), created {meta.get('created')}: "
                      f"{meta.get('counts', {}).get('firearms', 0)} firearms")
            db.commit()
        except Exception:
            db.rollback()
            raise

        # 2. Photos and documents: unpack beside the media folder, then swap in.
        new_media = settings.data_dir / "media.incoming"
        old_media = settings.data_dir / "media.previous"
        shutil.rmtree(new_media, ignore_errors=True)
        shutil.rmtree(old_media, ignore_errors=True)
        new_media.mkdir(parents=True)
        for info in z.infolist():
            name = info.filename
            if not name.startswith("media/") or info.is_dir():
                continue
            rel = Path(name[len("media/"):])
            if rel.is_absolute() or ".." in rel.parts or rel.parts[0] not in MEDIA_SUBDIRS:
                continue
            target = new_media / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src:
                media.write_file(target, src.read())        # encrypted with this copy's key
    for sub in MEDIA_SUBDIRS:
        (new_media / sub).mkdir(exist_ok=True)
    if settings.media_dir.exists():
        settings.media_dir.rename(old_media)
    new_media.rename(settings.media_dir)
    shutil.rmtree(old_media, ignore_errors=True)
    settings.ensure_dirs()
    discard(token)
    from . import keycheck
    keycheck.check(db)
    try:
        media.clean_photos_once(db, force=True)   # photos from older copies may still carry a location
    except Exception:  # noqa: BLE001
        pass
    try:   # history arrived with the file (or the file had none): don't rebuild it from this copy's audit log
        from ..models import AppMeta
        flag = db.get(AppMeta, "history_backfilled")
        if flag:
            flag.value = "1"
        else:
            db.add(AppMeta(key="history_backfilled", value="1"))
        db.commit()
    except Exception:  # noqa: BLE001
        db.rollback()
    return meta


def current_counts(db: Session) -> dict:
    out = {}
    for table in _tables():
        out[table.name] = db.execute(select(text("count(*)")).select_from(table)).scalar() or 0
    return out

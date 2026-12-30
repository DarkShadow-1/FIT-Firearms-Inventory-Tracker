"""Encrypted backups, restore, and database reset.

Every edition (encrypted SQLite database): .fit transfer files protected with the backup password –
the same format everywhere, restorable in any edition. (FIT 2.x Docker's .tar.gz/.tar.gz.age
PostgreSQL backups need FIT 2.6 – see INSTALL-DOCKER.md, 'Old backups'.)
"""
import json
import logging
import os
import struct
import shutil
import tempfile
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

from sqlalchemy import delete, text
from sqlalchemy.orm import Session

from ..config import settings
from ..db import SessionLocal
from ..lookups import seed_defaults
from ..models import (
    Accessory, AccessoryCategory, AccessoryPhoto, Action, Ammo, AmmoBrand, AmmoLoad, AppMeta, Caliber, Document, Finish, Firearm, GripMaterial,
    LightManufacturer, LightModel, Location, Manufacturer, OpticManufacturer, OpticModel, Photo,
    Seller, SightType, Style, ThreadSize,
)
from . import media

log = logging.getLogger("fit.backup")
_lock = threading.Lock()
PREFIX = "fit-backup-"


class BackupError(RuntimeError):
    pass


def _meta(db: Session, key: str) -> Optional[str]:
    m = db.get(AppMeta, key)
    return m.value if m else None


def _set_meta(db: Session, key: str, value: str) -> None:
    m = db.get(AppMeta, key)
    if m:
        m.value = value
    else:
        db.add(AppMeta(key=key, value=value))


def _is_sqlite() -> bool:
    return settings.database_url.startswith("sqlite")


def list_backups() -> list[Path]:
    if not settings.backup_dir.exists():
        return []
    files = list(settings.backup_dir.glob(PREFIX + "*.tar.gz*")) + \
        list(settings.backup_dir.glob(PREFIX + "*.fit")) + \
        list(settings.backup_dir.glob(PREFIX + "*-raw.zip"))
    return sorted(files, key=lambda p: p.name, reverse=True)


def fit_files() -> list[Path]:
    """Every .fit file directly in the backup folder (what Admin → Restore may open)."""
    d = settings.backup_dir
    if not d.is_dir():
        return []
    return [f for f in d.iterdir() if f.suffix == ".fit" and f.is_file()]


STALE_DAYS = 3          # red warning when a backup is this many days later than its schedule


# ---- schedule (Admin → Backups: daily, weekly, bi-weekly, monthly, every N days) -------------
def _prefs():
    from .. import prefs as prefs_mod
    return prefs_mod.load()


def keep_count() -> int:
    from .. import prefs as prefs_mod
    return prefs_mod.backup_keep()


def _add_months(d: date, n: int = 1) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    y, m = d.year + y, m + 1
    last = [31, 29 if (y % 4 == 0 and (y % 100 or y % 400 == 0)) else 28, 31, 30, 31, 30,
            31, 31, 30, 31, 30, 31][m - 1]
    return date(y, m, min(d.day, last))


def interval_days(p=None) -> int:
    """Days between automatic backups (monthly counts as 31 for warnings)."""
    p = p or _prefs()
    return {"daily": 1, "weekly": 7, "biweekly": 14, "monthly": 31}.get(p.backup_every, p.backup_days)


def next_date(last: date, p=None) -> date:
    p = p or _prefs()
    if p.backup_every == "monthly":
        return _add_months(last)
    return last + timedelta(days=interval_days(p))


def next_backup(db: Session, p=None) -> str:
    """When the next automatic backup is due, for the Admin page."""
    p = p or _prefs()
    if not settings.backups_enabled:
        return ""
    if settings.is_desktop:
        last = _meta(db, "last_backup")
        try:
            d = datetime.fromisoformat(last) if last else None
        except ValueError:
            d = None
        if not d:
            return "Next time FIT is open"
        due = datetime.combine(next_date(d.date(), p), d.time())
        return "Next time FIT is open" if due <= datetime.now() else f"{due:%m/%d/%Y} (while FIT is open)"
    last = _meta(db, "last_scheduled_backup_date")
    try:
        d = next_date(date.fromisoformat(last), p) if last else date.today()
    except ValueError:
        d = date.today()
    return f"{max(d, date.today()):%m/%d/%Y} at {settings.backup_time}"


def _same_drive(a: Path, b: Path) -> bool:
    """True if two folders are on the same disk (so one disk failure would take both)."""
    def existing(p: Path) -> Path:
        p = p.resolve()
        while not p.exists() and p != p.parent:
            p = p.parent
        return p
    try:
        a, b = existing(a), existing(b)
        if os.name == "nt":      # drive letter, or \\server\share for a network folder
            return a.drive.lower() == b.drive.lower()
        return os.stat(a).st_dev == os.stat(b).st_dev
    except OSError:
        return False


CLOUD_FOLDERS = ("onedrive", "icloud", "mobile documents", "dropbox", "google drive", "googledrive",
                 "box sync", "synology drive", "cloudstorage")


def _cloud_synced(folder: Path) -> bool:
    """Backups in a OneDrive / iCloud / Dropbox / Google Drive / Synology Drive folder are copied off this computer."""
    text = str(folder).lower().replace("\\", "/")
    return any(c in text for c in CLOUD_FOLDERS)


def status(db: Session) -> dict:
    files = list_backups()
    last = _meta(db, "last_backup")
    age_days = None
    if last:
        try:
            age_days = (datetime.now() - datetime.fromisoformat(last)).total_seconds() / 86400
        except ValueError:
            age_days = None
    return {
        "age_days": age_days,
        # red warning on the dashboard: backups on, and none for 3+ days
        "stale": settings.backups_enabled and age_days is not None
                 and age_days > interval_days() + STALE_DAYS - 1,
        "same_drive": (settings.is_desktop and not _cloud_synced(settings.backup_dir)
                       and _same_drive(settings.backup_dir, settings.data_dir)),
        "last": _meta(db, "last_backup"),
        "last_file": _meta(db, "last_backup_file"),
        "last_error": _meta(db, "last_backup_error"),
        "count": len(files),
        "used": _size(sum(p.stat().st_size for p in files if p.exists())),
        "free": (lambda f: _size(f) if f >= 0 else "")(_space()[0]) if settings.backup_dir.exists() else "",
        "encrypted": True,
        "dir": str(settings.backup_dir),
        "time": settings.backup_time,
        "keep": keep_count(),
        "enabled": settings.backups_enabled,
        "schedule": __import__("app.prefs", fromlist=["x"]).backup_label(_prefs()),
        "next": next_backup(db),
        "last_check": _meta(db, "last_backup_check"),
    }


def _run_desktop_backup(reason: str) -> Path:
    """Desktop apps and Docker 3.0+: a password-protected .fit transfer file (portable to any FIT copy)."""
    from . import transfer
    if not settings.backup_password:
        raise BackupError("No backup password is set.")
    settings.backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = settings.backup_dir / f"{PREFIX}{stamp}.fit"
    with SessionLocal() as db:
        try:
            transfer.export_file(db, settings.backup_password, target)
            try:
                _CHECK[target.name] = verify_desktop(target)
                log.info("Backup checked: %s", _CHECK[target.name])
            except BackupError as exc:
                target.unlink(missing_ok=True)
                _record_error(str(exc))
                raise
            return target
        except transfer.TransferError as exc:
            target.unlink(missing_ok=True)
            if "can't be read" not in str(exc):
                _record_error(str(exc))
                raise BackupError(str(exc)) from exc
            log.warning("Serial numbers unreadable (%s); saving a raw copy instead", exc)
        except Exception as exc:  # noqa: BLE001
            target.unlink(missing_ok=True)
            _record_error(str(exc))
            raise BackupError(str(exc)) from exc
    return _raw_desktop_copy(stamp)


def _raw_desktop_copy(stamp: str) -> Path:
    """Exact copy of the database file and photos (serials stay encrypted as they are), used when
    a .fit file can't be made because some serial numbers can't be read with the current key."""
    import sqlite3
    import zipfile
    from sqlalchemy.engine import make_url
    from ..db import DB_KEY
    db_path = Path(make_url(settings.database_url).database)
    target = settings.backup_dir / f"{PREFIX}{stamp}-raw.zip"
    with tempfile.TemporaryDirectory() as tmp:
        snap = Path(tmp) / "fit.db"
        if DB_KEY:   # the copy stays encrypted with this computer's database key
            import sqlcipher3 as mod
        else:
            mod = sqlite3
        src, dst = mod.connect(str(db_path)), mod.connect(str(snap))
        try:
            if DB_KEY:
                for c in (src, dst):
                    c.execute(f"PRAGMA key = \"x'{DB_KEY}'\"")
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
            z.write(snap, "fit.db")
            z.writestr("README.txt",
                       "FIT raw backup: an exact copy of the database (fit.db) and photos, made because "
                       "some serial numbers could not be read with the current encryption key.\n"
                       + ("The database is encrypted with this computer's database key, so it only opens "
                          "in FIT on this computer.\n" if DB_KEY else "")
                       + "To use it, replace fit.db in FIT's data folder with this one (FIT closed).\n")
            for sub in ("photos", "documents", "accessories"):
                root = settings.media_dir / sub
                if root.exists():
                    for f in root.rglob("*"):
                        if f.is_file():
                            z.write(f, "media/" + f.relative_to(settings.media_dir).as_posix(),
                                    compress_type=zipfile.ZIP_STORED)
    return target


_CHECK: dict = {}      # file name -> what the check found (filled while the backup is made)


def _record_check(db, name: str, passed: bool, detail: str) -> None:
    """Remember the latest check (Admin → Backups) and each kept file's result (the ✓ in the list)."""
    _set_meta(db, "last_backup_check", json.dumps({
        "time": datetime.now().isoformat(timespec="seconds"), "file": name,
        "passed": passed, "detail": detail}))
    if passed:
        try:
            checks = json.loads(_meta(db, "backup_checks") or "{}")
        except ValueError:
            checks = {}
        keep = {p.name for p in list_backups()}
        checks = {k: v for k, v in checks.items() if k in keep}
        checks[name] = {"time": datetime.now().isoformat(timespec="minutes"), "detail": detail}
        _set_meta(db, "backup_checks", json.dumps(checks))


def last_check(db) -> dict:
    try:
        return json.loads(_meta(db, "last_backup_check") or "{}")
    except ValueError:
        return {}


def file_checks(db) -> dict:
    try:
        return json.loads(_meta(db, "backup_checks") or "{}")
    except ValueError:
        return {}


def check_detail(name: str) -> str:
    return _CHECK.get(name, "")


def run_backup(reason: str = "scheduled") -> Path:
    """Create fit-backup-YYYYMMDD-HHMMSS.fit, check it, and
    send a backup alert if it fails (or works again after failing)."""
    from . import alerts
    try:
        target = _run_backup(reason)
    except Exception as exc:  # noqa: BLE001
        msg = str(exc) or exc.__class__.__name__
        if not isinstance(exc, BackupError):
            _record_error(msg)
        if msg.startswith("Backup check failed"):
            try:
                with SessionLocal() as db:
                    _record_check(db, "", False, msg)
                    from ..audit import log_event
                    log_event(db, "backup-failed", msg[:250])
                    db.commit()
            except Exception:  # noqa: BLE001
                log.exception("Recording the backup check failed")
        try:
            alerts.backup_failed(msg)
        except Exception:  # noqa: BLE001
            log.exception("Backup alert failed")
        raise
    try:
        alerts.backup_ok(target.name)
    except Exception:  # noqa: BLE001
        log.exception("Backup alert failed")
    return target


def _run_backup(reason: str) -> Path:
    with _lock:
        target = _run_desktop_backup(reason)
        _prune()
        with SessionLocal() as db:
            _set_meta(db, "last_backup", datetime.now().isoformat(timespec="seconds"))
            _set_meta(db, "last_backup_file", target.name)
            _set_meta(db, "last_backup_error", "")
            detail = _CHECK.get(target.name, "")
            if detail:
                _record_check(db, target.name, True, detail)
            from ..audit import log_event
            log_event(db, "backup", f"{target.name} ({reason}) – checked: {detail or 'not checked'}")
            db.commit()
        return target


def _record_error(msg: str) -> None:
    try:
        with SessionLocal() as db:
            _set_meta(db, "last_backup_error", f"{datetime.now():%Y-%m-%d %H:%M} {msg}"[:1000])
            db.commit()
    except Exception:  # noqa: BLE001
        pass


# ---- checking a finished backup (2.2) ------------------------------------------
class _Tail:
    """A write-only sink for decrypt_stream that keeps only the last `keep` bytes."""
    def __init__(self, keep: int = 8 * 1024 * 1024):
        self.keep, self.buf, self.total = keep, bytearray(), 0

    def write(self, b: bytes) -> int:
        self.total += len(b)
        self.buf += b
        if len(self.buf) > self.keep * 2:
            del self.buf[:-self.keep]
        return len(b)


def _zip_names(tail: bytes, total: int) -> list[str]:
    """Names in a zip's central directory, read from the end of the file (no temporary copy)."""
    i = tail.rfind(b"PK\x05\x06")
    if i < 0 or len(tail) - i < 22:
        raise BackupError("the end of the archive is missing")
    entries, cd_size, cd_off = struct.unpack("<xxxxxxxxxxHIIxx", tail[i:i + 22])[0:3]
    j = tail.rfind(b"PK\x06\x06", 0, i)            # ZIP64 end record (big backups)
    if j >= 0 and len(tail) - j >= 56:
        entries, cd_size, cd_off = struct.unpack("<QQQ", tail[j + 32:j + 56])
        end_of_cd = j
    else:
        end_of_cd = i
    start = len(tail) - (total - cd_off)               # where the central directory starts in `tail`
    if start < 0 or cd_off + cd_size != total - (len(tail) - end_of_cd):
        raise BackupError("the archive's index doesn't match its size")
    names, k = [], start
    for _ in range(entries):
        if tail[k:k + 4] != b"PK\x01\x02":
            raise BackupError("the archive's index is damaged")
        n, m, c = struct.unpack("<HHH", tail[k + 28:k + 34])
        names.append(tail[k + 46:k + 46 + n].decode("utf-8", "replace"))
        k += 46 + n + m + c
    return names


def verify_desktop(path: Path) -> str:
    """Read the whole .fit back with the backup password: every block must decrypt and the zip
    inside must be complete and hold the data. Nothing is written to disk."""
    from . import transfer
    sink = _Tail()
    try:
        with open(path, "rb") as src:
            transfer.decrypt_stream(src, sink, settings.backup_password)
    except transfer.TransferError as exc:
        raise BackupError(f"Backup check failed: {exc}") from None
    try:
        names = _zip_names(bytes(sink.buf), sink.total)
    except BackupError as exc:
        raise BackupError(f"Backup check failed: {exc}") from None
    if "data.json" not in names:
        raise BackupError("Backup check failed: the data is missing from the file")
    media_n = sum(1 for n in names if n.startswith("media/"))
    return f"complete – data and {media_n} photo/document file{'s' if media_n != 1 else ''}"


def _prune() -> None:
    for old in list_backups()[keep_count():]:
        old.unlink(missing_ok=True)


def _size(n: float) -> str:
    for unit in ("bytes", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:,.0f} {unit}" if unit == "bytes" else f"{n:,.1f} {unit}"
        n /= 1024
    return ""


def _space() -> tuple[int, int]:
    """(bytes free in the backup folder, bytes used by FIT's backups there)."""
    try:
        free = shutil.disk_usage(settings.backup_dir).free
    except OSError:
        free = -1
    used = sum(p.stat().st_size for p in list_backups() if p.exists())
    return free, used


def _cleanup_leftovers() -> None:
    """Partial files from failed backups (older versions wrote straight to the final name, so an
    empty file could be left looking like a backup)."""
    for p in settings.backup_dir.glob(f".{PREFIX}*.partial"):
        p.unlink(missing_ok=True)
    for p in list_backups():
        try:
            if p.stat().st_size == 0:
                p.unlink()
        except OSError:
            pass


def _make_room(need: int) -> None:
    """Before writing a backup: clear leftovers, remove the backups that this one will push past
    FIT_BACKUP_KEEP anyway (normally done afterwards – too late when the disk is full), then check
    that the new backup fits. Never removes more than the normal keep rule would."""
    _cleanup_leftovers()
    for old in list_backups()[max(keep_count() - 1, 0):]:
        old.unlink(missing_ok=True)
    free, used = _space()
    margin = max(1024 * 1024, need // 10)          # 10% (at least 1 MB) to spare
    if 0 <= free < need + margin:
        raise BackupError(_explain("not enough space", need))


def _explain(msg: str, need: int) -> str:
    """A plain-language error when the backup folder is full; other errors as they are."""
    if "space" not in msg.lower():
        return msg
    free, used = _space()
    n = len(list_backups())
    return (f"The backup folder is full: this backup needs about {_size(need)}, and only "
            f"{_size(max(free, 0))} is free. FIT's {n} backup{'s' if n != 1 else ''} there "
            f"use{'s' if n == 1 else ''} {_size(used)}. Free up space on that drive, or keep fewer backups "
            f"(Admin → Backups → Keep, now {keep_count()}).")


# ---- scheduler ----------------------------------------------------------------
def _due_desktop(db: Session) -> bool:
    """Desktop: the computer may be off at night, so back up whenever FIT is open and the last
    backup is as old as the schedule (a day, a week, …)."""
    last = _meta(db, "last_backup")
    if not last:
        return True
    try:
        d = datetime.fromisoformat(last)
    except ValueError:
        return True
    return datetime.now() >= datetime.combine(next_date(d.date()), d.time())


def _due(db: Session) -> bool:
    if settings.is_desktop:                 # the computer may be off at night
        return _due_desktop(db)
    try:
        hh, mm = (int(x) for x in settings.backup_time.split(":"))
    except ValueError:
        hh, mm = 2, 30
    now = datetime.now()
    if (now.hour, now.minute) < (hh, mm):
        return False
    last = _meta(db, "last_scheduled_backup_date")
    if not last:
        return True
    try:
        return now.date() >= next_date(date.fromisoformat(last))
    except ValueError:
        return True


def _loop() -> None:
    from . import alerts
    while True:
        try:
            with SessionLocal() as db:
                due = _due(db)
                alerts.check_overdue(db, _meta(db, "last_backup"), interval_days() * 24)
            if due:
                with SessionLocal() as db:
                    _set_meta(db, "last_scheduled_backup_date", datetime.now().date().isoformat())
                    db.commit()
                run_backup("scheduled")
        except Exception as exc:  # noqa: BLE001
            log.error("Scheduled backup failed: %s", exc)
        time.sleep(60)


def start_scheduler() -> None:
    if settings.backups_enabled:
        threading.Thread(target=_loop, name="fit-backup", daemon=True).start()


# ---- restore & reset ----------------------------------------------------------
def restore(path: Path) -> None:
    """Replace the database and media with the contents of a backup file."""
    if path.suffix != ".fit":
        raise BackupError("This is a backup from FIT 2.x (PostgreSQL, .tar.gz). FIT 3 and 4 can't restore it "
                          "directly: open it with FIT 2.6 once (see INSTALL-DOCKER.md, 'Old backups'), or use a "
                          "Transfer file.")
    from . import transfer
    import secrets as _secrets
    token = _secrets.token_hex(8)
    try:
        transfer.open_file(path, settings.backup_password, token)
    except transfer.TransferError as exc:
        raise BackupError(f"{path.name}: {exc}") from exc
    with SessionLocal() as db:
        transfer.apply(db, token)


DATA_TABLES = [AccessoryPhoto, Photo, Document, Accessory, AccessoryCategory, Ammo, AmmoLoad, AmmoBrand, Firearm, OpticModel, OpticManufacturer,
               LightModel, LightManufacturer, ThreadSize, Seller, SightType, Location,
               GripMaterial, Action, Caliber, Finish, Manufacturer, Style]


def reset_database(db: Session) -> None:
    """Delete all inventory data and lists (keeps the login and audit log)."""
    from ..models import Base
    names = {m.__table__.name for m in DATA_TABLES}
    # children before parents, worked out from the foreign keys (so new tables can't break it)
    for table in reversed(Base.metadata.sorted_tables):
        if table.name in names:
            db.execute(delete(table))
    for key in ("import_done", "thread_sizes_seeded", "accessory_categories_seeded"):
        db.execute(delete(AppMeta).where(AppMeta.key == key))
    db.commit()
    media.wipe_all_media()
    seed_defaults(db)


def schema_version(db: Session) -> str:
    try:
        return db.execute(text("SELECT version_num FROM alembic_version")).scalar() or "?"
    except Exception:  # noqa: BLE001
        db.rollback()
        return "?"

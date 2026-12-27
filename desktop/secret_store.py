"""Where the desktop app keeps its secrets, and recovery of the right encryption key.

Windows: one Credential Manager entry ("FIT - Firearms Inventory Tracker/secrets") holding all
secrets as JSON. (FIT 1.4.0–1.4.1 used three separate keyring entries, which keyring juggles under
shared names; those are still read so nothing is lost.)
macOS / others: one system keyring entry (macOS Keychain: service "FIT - Firearms Inventory Tracker",
account "secrets"), or a file if no keyring is available.

From FIT 2.0 the database file itself (fit.db) is encrypted with SQLCipher using "database_key".
Keys FIT has used before are kept in the same entry ("previous_keys"), so a replaced key can
still be found.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

log = logging.getLogger("fit.secrets")

SERVICE = "FIT - Firearms Inventory Tracker"
TARGET = SERVICE + "/secrets"
NAMES = ("session_secret", "encryption_key", "backup_password", "database_key")
ENCRYPTED_COLUMNS = {"firearms": ("serial_number", "optic_serial", "light_serial"),
                     "accessories": ("serial_number",)}


# ---------------------------------------------------------------------------
# Windows Credential Manager (direct, one entry)
# ---------------------------------------------------------------------------
def _wincred():
    if sys.platform != "win32":
        return None
    try:
        from win32ctypes.pywin32 import pywintypes, win32cred
        return win32cred, pywintypes
    except Exception as exc:  # noqa: BLE001
        log.warning("Credential Manager not available: %s", exc)
        return None


def _blob_text(blob) -> str:
    if isinstance(blob, str):
        return blob
    for enc in ("utf-16-le", "utf-8"):
        try:
            return blob.decode(enc)
        except UnicodeDecodeError:
            continue
    return ""


def read_store() -> dict | None:
    """The single-entry secrets (Windows) or the keyring values (other systems)."""
    wc = _wincred()
    if wc:
        win32cred, pywintypes = wc
        try:
            c = win32cred.CredRead(TargetName=TARGET, Type=win32cred.CRED_TYPE_GENERIC)
            return json.loads(_blob_text(c["CredentialBlob"]))
        except pywintypes.error as e:
            if getattr(e, "winerror", None) == 1168:  # not found
                return None
            raise
        except ValueError:
            return None
    try:
        import keyring
        raw = keyring.get_password(SERVICE, "secrets")   # one entry (macOS Keychain etc.)
        if raw:
            try:
                data = json.loads(raw)
                if isinstance(data, dict) and data.get("encryption_key"):
                    return data
            except ValueError:
                pass
        return None
    except Exception as exc:  # noqa: BLE001
        log.warning("Keyring not available: %s", exc)
        return None


def _with_history(sec: dict) -> dict:
    """The values to store: the current secrets plus every key stored before them (never lose a key)."""
    out = {n: sec[n] for n in NAMES if sec.get(n)}
    prev = list(sec.get("previous_keys") or [])
    try:
        old = read_store() or {}
    except Exception:  # noqa: BLE001
        old = {}
    for k in [old.get("database_key"), old.get("encryption_key"), *(old.get("previous_keys") or [])]:
        if isinstance(k, str) and k and k not in prev:
            prev.append(k)
    prev = [k for k in prev if k not in (out.get("database_key"), out.get("encryption_key"))]
    if prev:
        out["previous_keys"] = prev[-20:]
    return out


def write_store(sec: dict) -> bool:
    data = json.dumps(_with_history(sec))
    wc = _wincred()
    if wc:
        win32cred, _ = wc
        win32cred.CredWrite({
            "Type": win32cred.CRED_TYPE_GENERIC, "TargetName": TARGET, "UserName": "fit",
            "CredentialBlob": data,
            "Comment": "FIT – Firearms Inventory Tracker secrets (do not delete)",
            "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE}, 0)
        return True
    try:
        import keyring
        keyring.set_password(SERVICE, "secrets", data)
        return True
    except Exception as exc:  # noqa: BLE001
        log.warning("Could not save to keyring: %s", exc)
        return False


def _flatten(where: str, data: dict) -> list[tuple[str, str]]:
    out = []
    for k, v in data.items():
        if isinstance(v, str):
            out.append((f"{where}:{k}", v))
        elif isinstance(v, list):
            out += [(f"{where}:{k}[{i}]", x) for i, x in enumerate(v) if isinstance(x, str)]
    return out


def all_stored_values() -> list[tuple[str, str]]:
    """Every value FIT has ever stored in the credential store: (where, value)."""
    out = []
    wc = _wincred()
    if wc:
        win32cred, _ = wc
        # Windows only filters by name *prefix*, and the older entries are named
        # "<name>@FIT - …", so list all of this user's credentials and pick FIT's ones.
        try:
            creds = win32cred.CredEnumerate() or []
        except Exception as exc:  # noqa: BLE001  (none at all raises)
            log.info("Listing credentials: %s", exc)
            creds = []
        creds = [c for c in creds if SERVICE in (c.get("TargetName") or "")]
        for c in creds:
            text = _blob_text(c.get("CredentialBlob") or b"")
            where = f"{c.get('TargetName')} ({c.get('UserName')})"
            try:
                data = json.loads(text)
                if isinstance(data, dict):
                    out += _flatten(where, data)
                    continue
            except ValueError:
                pass
            out.append((where, text))
    else:
        try:
            import keyring
            raw = keyring.get_password(SERVICE, "secrets")
            if raw:
                try:
                    out += _flatten("keyring:secrets", json.loads(raw))
                except ValueError:
                    pass
            for n in NAMES:   # older separate entries
                v = keyring.get_password(SERVICE, n)
                if v:
                    out.append((f"keyring:{n}", v))
        except Exception:  # noqa: BLE001
            pass
    return out


# ---------------------------------------------------------------------------
# Matching keys to the database, and repair
# ---------------------------------------------------------------------------
def _fernet(key: str):
    from cryptography.fernet import Fernet
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(key.encode("utf-8")).digest()))


# ---------------------------------------------------------------------------
# The encrypted database file (SQLCipher)
# ---------------------------------------------------------------------------
def is_plain(db: Path) -> bool:
    """True if `db` is an ordinary (unencrypted) SQLite file."""
    try:
        with open(db, "rb") as f:
            return f.read(16) == b"SQLite format 3\x00"
    except OSError:
        return False


def connect(db: Path, key: str | None = None, read_only: bool = False):
    """Open the database: plain SQLite, or SQLCipher with the 256-bit raw key (64 hex characters)."""
    if not key:
        return sqlite3.connect(f"file:{db}?mode=ro", uri=True) if read_only else sqlite3.connect(db)
    import sqlcipher3
    con = sqlcipher3.connect(f"file:{db}?mode=ro", uri=True) if read_only else sqlcipher3.connect(str(db))
    con.execute("PRAGMA cipher_log_level = NONE")      # a wrong key is expected while searching
    con.execute(f"PRAGMA key = \"x'{key}'\"")
    return con


def _is_hex_key(k) -> bool:
    return isinstance(k, str) and len(k) == 64 and all(c in "0123456789abcdef" for c in k.lower())


def opens(db: Path, key: str) -> bool:
    if not _is_hex_key(key):
        return False
    try:
        con = connect(db, key, read_only=True)
        try:
            con.execute("SELECT count(*) FROM sqlite_master").fetchone()
            return True
        finally:
            con.close()
    except Exception:  # noqa: BLE001  (sqlcipher3.DatabaseError: file is not a database)
        return False


def find_db_key(db: Path, keys) -> str | None:
    """The key (of `keys`) that opens the encrypted database, if any."""
    for k in dict.fromkeys(k for k in keys if k):
        if opens(db, k):
            return k
    return None


def _counts(con) -> dict:
    names = [r[0] for r in con.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    return {n: con.execute(f'SELECT count(*) FROM "{n}"').fetchone()[0] for n in names}


def encrypt_file(db: Path, key: str) -> dict:
    """Turn the plain SQLite file `db` into an encrypted one, in place. The encrypted copy is made
    and checked (integrity, same tables and row counts) before it replaces the original; on any
    problem the original is left exactly as it was. Returns the row counts."""
    import sqlcipher3
    tmp = db.with_name(db.name + ".encrypting")
    tmp.unlink(missing_ok=True)
    src = sqlite3.connect(db)
    try:
        src.execute("PRAGMA wal_checkpoint(TRUNCATE)")      # recent changes live in fit.db-wal
        src.execute("PRAGMA journal_mode=DELETE")
        before = _counts(src)
        version = src.execute("PRAGMA user_version").fetchone()[0]
    finally:
        src.close()
    con = sqlcipher3.connect(str(db))      # sqlcipher3 opens plain files too (no key)
    try:
        con.execute(f"ATTACH DATABASE ? AS enc KEY \"x'{key}'\"", (str(tmp),))
        con.execute("SELECT sqlcipher_export('enc')")
        con.execute(f"PRAGMA enc.user_version = {int(version)}")
        con.execute("DETACH DATABASE enc")
    finally:
        con.close()
    chk = connect(tmp, key)
    try:
        ok = chk.execute("PRAGMA integrity_check").fetchone()[0]
        after = _counts(chk)
    finally:
        chk.close()
    if ok != "ok" or after != before or is_plain(tmp):
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"encrypted copy failed its check ({ok}; {before} vs {after})")
    os.replace(tmp, db)
    for extra in ("-wal", "-shm", "-journal"):
        Path(str(db) + extra).unlink(missing_ok=True)
    return after


# ---------------------------------------------------------------------------
# Serial-number key (Fernet) matching and repair
# ---------------------------------------------------------------------------
def _tokens(db: Path, db_key: str | None = None) -> list[tuple[str, int, str, str]]:
    """Every encrypted value: (table, row id, column, token)."""
    if not db.exists():
        return []
    try:
        con = connect(db, db_key, read_only=True)
    except Exception:  # noqa: BLE001
        return []
    out = []
    try:
        for table, wanted in ENCRYPTED_COLUMNS.items():
            cols = [r[1] for r in con.execute(f"PRAGMA table_info({table})")]
            use = [c for c in wanted if c in cols]
            if not use:
                continue
            for row in con.execute(f"SELECT id, {', '.join(use)} FROM {table}"):
                for col, v in zip(use, row[1:]):
                    if v:
                        out.append((table, row[0], col, v))
        return out
    except Exception:  # noqa: BLE001  (sqlite3 / sqlcipher3 errors)
        return out
    finally:
        con.close()


def score(key: str, tokens) -> int:
    from cryptography.fernet import InvalidToken
    f, n = _fernet(key), 0
    for *_, t in tokens:
        try:
            f.decrypt(t.encode("ascii"))
            n += 1
        except (InvalidToken, ValueError):
            pass
    return n


def choose_and_repair(db: Path, candidates: list[tuple[str, dict]],
                      db_key: str | None = None) -> tuple[str, dict] | None:
    """Pick the secrets whose key reads the most serials. If serials were saved with more than one
    known key, re-encrypt them all with the chosen key (after copying the database)."""
    tokens = _tokens(db, db_key)
    if not candidates:
        return None
    if not tokens:
        return candidates[0]
    keys = []
    for where, sec in candidates:
        k = sec.get("encryption_key")
        if k and k not in [x[1] for x in keys]:
            keys.append((where, k, score(k, tokens)))
    keys.sort(key=lambda x: -x[2])
    best_where, best_key, best_n = keys[0]
    log.info("Encryption keys found: %s; %d encrypted values in the database",
             [(w, n) for w, _, n in keys], len(tokens))
    chosen = next(c for c in candidates if c[1].get("encryption_key") == best_key)
    if best_n == len(tokens):
        return chosen
    helpers = [k for _, k, n in keys[1:] if n > 0]
    if not helpers:
        log.error("%d of %d serial numbers can't be read with any stored key",
                  len(tokens) - best_n, len(tokens))
        return chosen
    # Repair: re-encrypt everything with the best key.
    from cryptography.fernet import InvalidToken
    backup = db.with_name(f"fit.db.before-key-repair-{datetime.now():%Y%m%d-%H%M%S}")
    shutil.copy2(db, backup)
    for extra in ("-wal", "-shm"):
        if Path(str(db) + extra).exists():
            shutil.copy2(str(db) + extra, str(backup) + extra)
    target = _fernet(best_key)
    readers = [_fernet(best_key)] + [_fernet(k) for k in helpers]
    fixed = unreadable = 0
    con = connect(db, db_key)
    try:
        for table, fid, col, tok in tokens:
            plain = None
            for i, f in enumerate(readers):
                try:
                    plain = f.decrypt(tok.encode("ascii"))
                    if i == 0:
                        plain = None  # already readable with the chosen key
                        break
                    break
                except (InvalidToken, ValueError):
                    continue
            if plain is None:
                continue
            con.execute(f"UPDATE {table} SET {col} = ? WHERE id = ?",
                        (target.encrypt(plain).decode("ascii"), fid))
            fixed += 1
        con.commit()
    finally:
        con.close()
    unreadable = len(tokens) - score(best_key, _tokens(db, db_key))
    log.warning("Key repair: re-encrypted %d serial number(s) with one key (copy of the database "
                "saved as %s); %d still unreadable", fixed, backup.name, unreadable)
    return chosen

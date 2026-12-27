"""FIT 2.0 whole-database encryption (SQLCipher): upgrade, key changes and a lost key.

    python desktop/test_db_encryption.py

1) A new database is created encrypted.
2) Upgrade: a plain (FIT 1.x) database with data is encrypted on the next start, nothing lost.
3) The stored key is replaced: the old key is kept in the store's history and still opens it.
4) The key is lost: "Quit" leaves everything untouched; "Start fresh" keeps the locked file
   (fit.db.locked-…) and opens a new, encrypted, empty database.
Uses the real credential store (Credential Manager / Keychain), and clears FIT's entry at the end.
"""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import secret_store as ss  # noqa: E402
from test_key_recovery import clear_store, db_key  # noqa: E402


def run_fit(home, *args, **env):
    e = {**os.environ, "FIT_DESKTOP_HOME": str(home), "FIT_BACKUPS_ENABLED": "false", **env}
    e.pop("FIT_DB_KEY", None)
    r = subprocess.run([sys.executable, str(HERE / "fit_desktop.py"), *args], env=e,
                       capture_output=True, text=True, timeout=600)
    return r


def log_tail(home, n=40):
    try:
        return "\n".join((home / "fit.log").read_text(encoding="utf-8").splitlines()[-n:])
    except OSError:
        return "(no fit.log)"


MAGIC = b"FITM\x01"


def media_files(home):
    root = home / "data" / "media"
    return sorted(p for p in root.rglob("*") if p.is_file()) if root.exists() else []


def decrypt(blob, db_key):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from fit_desktop import media_key
    if not blob.startswith(MAGIC):
        return blob
    k = bytes.fromhex(media_key(db_key))
    return AESGCM(k).decrypt(blob[5:17], blob[17:], MAGIC)


def counts(con):
    names = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    return {n: con.execute(f'SELECT count(*) FROM "{n}"').fetchone()[0] for n in names}


def check(cond, msg, home=None):
    print(("  PASS " if cond else "  FAIL ") + msg)
    if not cond:
        if home:
            print(log_tail(home))
        raise SystemExit(1)


def main():
    import sqlcipher3
    clear_store()
    home = Path(tempfile.mkdtemp(prefix="fit-enc-"))
    db = home / "fit.db"

    print("1) New database")
    r = run_fit(home, "--selftest")
    check(r.returncode == 0, "self-test passed", home)
    key = db_key(home)
    check(ss._is_hex_key(key), "a 256-bit database key is stored")
    check(db.exists() and not ss.is_plain(db), "fit.db is encrypted")
    con = ss.connect(db, key)
    rows = counts(con)
    con.close()
    check(rows.get("firearms", 0) > 0, f"opens with the key ({rows['firearms']} firearms)")
    files = media_files(home)
    check(files and all(p.read_bytes().startswith(MAGIC) for p in files),
          f"photos and documents are encrypted ({len(files)} files)")

    print("2) Upgrade from a plain (1.x) database")
    plain = home / "plain.db"
    c = sqlcipher3.connect(str(db))
    c.execute(f"PRAGMA key = \"x'{key}'\"")
    ver = c.execute("PRAGMA user_version").fetchone()[0]
    c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    c.execute(f"ATTACH DATABASE '{plain.as_posix()}' AS p KEY ''")
    c.execute("SELECT sqlcipher_export('p')")
    c.execute(f"PRAGMA p.user_version = {ver}")
    c.execute("DETACH DATABASE p")
    c.close()
    for extra in ("-wal", "-shm"):
        Path(str(db) + extra).unlink(missing_ok=True)
    os.replace(plain, db)
    # 2.0 kept photos and documents as plain files
    plain_media = {}
    for f in media_files(home):
        plain_media[f] = decrypt(f.read_bytes(), key)
        f.write_bytes(plain_media[f])
    # a plain safety copy left by an older key repair
    (home / "fit.db.before-key-repair-20250101-000000").write_bytes(db.read_bytes())
    # a 1.x credential store: no database key
    store = ss.read_store() or json.loads((home / "secrets.json").read_text())
    old = {k: store[k] for k in ("session_secret", "encryption_key", "backup_password")}
    clear_store()
    if not ss.write_store(old):
        (home / "secrets.json").write_text(json.dumps(old))
    else:
        (home / "secrets.json").unlink(missing_ok=True)
    check(ss.is_plain(db), "set up: fit.db is a plain SQLite file with data")
    p = sqlite3.connect(db)
    before = counts(p)
    p.close()
    r = run_fit(home, "--check-key")
    check(r.returncode == 0, "FIT started", home)
    key2 = db_key(home)
    check(ss._is_hex_key(key2), "a database key was created and stored")
    check(not ss.is_plain(db), "fit.db is now encrypted", home)
    con = ss.connect(db, key2)
    after = counts(con)
    integrity = con.execute("PRAGMA integrity_check").fetchone()[0]
    con.close()
    check(after == before, f"every table and row kept ({sum(after.values())} rows in {len(after)} tables)")
    check(integrity == "ok", "integrity check")
    check(not ss.is_plain(home / "fit.db.before-key-repair-20250101-000000"),
          "the old plain safety copy was encrypted too")
    check(not list(home.glob("*.encrypting")), "no temporary files left")
    check(all(f.read_bytes().startswith(MAGIC) for f in plain_media),
          f"the plain photos/documents were encrypted ({len(plain_media)} files)", home)
    check(all(decrypt(f.read_bytes(), key2) == b for f, b in plain_media.items()),
          "and their contents are unchanged")
    r = run_fit(home, "--selftest")
    check(r.returncode == 0, "self-test passes on the upgraded database", home)

    print("3) The stored key is replaced")
    cur = ss.read_store() or json.loads((home / "secrets.json").read_text())
    cur["database_key"] = "f" * 64
    if not ss.write_store(cur):
        (home / "secrets.json").write_text(json.dumps({**cur, "previous_keys": [key2]}))
    r = run_fit(home, "--check-key")
    check(r.returncode == 0, "FIT started", home)
    check(db_key(home) == key2, "the old key was found in the history and put back")

    print("4) The key is lost")
    clear_store()
    (home / "secrets.json").unlink(missing_ok=True)
    raw = db.read_bytes()
    r = run_fit(home, "--check-key", FIT_LOCKED_DB_ACTION="quit")
    check(r.returncode == 0 and db.read_bytes() == raw, "Quit: FIT stops and leaves the database untouched")
    check((ss.read_store() or {}).get("database_key") is None and not (home / "secrets.json").exists(),
          "Quit: no new key was written")
    r = run_fit(home, "--selftest", FIT_LOCKED_DB_ACTION="fresh")
    check(r.returncode == 0, "Start fresh: FIT starts", home)
    locked = list(home.glob("fit.db.locked-*"))
    check(any(p.read_bytes() == raw for p in locked), "the locked database is kept (renamed)")
    check(list((home / "data").glob("media.locked-*")), "its photos are kept too (data/media.locked-…)")
    check(db.exists() and not ss.is_plain(db) and ss.opens(db, db_key(home)),
          "the new database is encrypted")
    check(ss.opens(next(p for p in locked if not p.name.endswith(("-wal", "-shm"))), key2),
          "the locked file still opens with its original key")

    clear_store()
    print("\nDATABASE ENCRYPTION TEST PASSED")


if __name__ == "__main__":
    main()

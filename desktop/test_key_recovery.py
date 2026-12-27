"""Recreates the 1.4.0 key problem and checks that FIT recovers it.

Data encrypted with key K1; the credential store now holds K2 (and one record was re-saved with
K2); K1 still exists in an older credential entry. Expected: FIT picks K1, re-encrypts the K2 record,
every serial reads again, and the store is fixed.   python desktop/test_key_recovery.py
"""
import base64
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SVC = "FIT - Firearms Inventory Tracker"
sys.path.insert(0, str(HERE))
import secret_store as ss  # noqa: E402


def fernet(k):
    from cryptography.fernet import Fernet
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(k.encode()).digest()))


def clear_store():
    if sys.platform == "win32":
        from win32ctypes.pywin32 import win32cred
        try:
            creds = [c for c in (win32cred.CredEnumerate() or []) if SVC in c["TargetName"]]
        except Exception:
            creds = []
        for c in creds:
            win32cred.CredDelete(c["TargetName"], win32cred.CRED_TYPE_GENERIC)
    else:
        import keyring
        for n in (*ss.NAMES, "secrets"):
            try:
                keyring.delete_password(SVC, n)
            except Exception:
                pass


def db_key(home):
    cur = ss.read_store() or {}
    if cur.get("database_key"):
        return cur["database_key"]
    f = home / "secrets.json"
    return json.loads(f.read_text()).get("database_key") if f.exists() else None


def run_fit(home, *args):
    env = {**os.environ, "FIT_DESKTOP_HOME": str(home), "FIT_BACKUPS_ENABLED": "false"}
    return subprocess.run([sys.executable, str(HERE / "fit_desktop.py"), *args], env=env,
                          capture_output=True, text=True, timeout=600)


def main():
    import keyring
    home = Path(tempfile.mkdtemp(prefix="fit-keytest-"))
    clear_store()
    k1 = "1" * 64
    # 1) FIT 1.4.0 layout: three separate keyring entries holding K1
    for n, v in (("session_secret", "s" * 64), ("encryption_key", k1), ("backup_password", "bbb-bbb-bbb-bbb")):
        keyring.set_password(SVC, n, v)
    r = run_fit(home, "--selftest")       # imports the example spreadsheet with K1
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]
    db = home / "fit.db"
    toks = ss._tokens(db, db_key(home))
    if not (toks and ss.score(k1, toks) == len(toks)):
        print((home / "fit.log").read_text(encoding="utf-8")[-3000:])
        raise AssertionError("data should be encrypted with K1")
    print(f"1) {len(toks)} serials saved with K1 (old three-entry layout read correctly)")

    # 2) The key switches: store now says K2, and one record gets re-saved with K2
    k2 = "2" * 64
    dk = db_key(home)
    assert dk and not ss.is_plain(db), "the database should be encrypted"
    ss.write_store({"session_secret": "t" * 64, "encryption_key": k2, "backup_password": "ccc-ccc-ccc-ccc",
                    "database_key": dk})
    con = ss.connect(db, dk)
    con.execute("DELETE FROM app_meta WHERE key='encryption_key_check'")
    table, fid, col, _ = toks[0]
    con.execute(f"UPDATE {table} SET {col}=? WHERE id=?", (fernet(k2).encrypt(b"RESAVED-1").decode(), fid))
    con.commit(); con.close()
    if sys.platform != "win32":  # here the old entries ARE the store; keep K1 in the secrets file
        (home / "secrets.json").write_text(json.dumps({"encryption_key": k1, "database_key": dk}))
    print("2) store switched to K2; one serial re-saved with K2 (like Dave's PC)")

    # 3) Start FIT: it must pick K1, repair the K2 value, and fix the store
    r = run_fit(home, "--check-key")
    log = (home / "fit.log").read_text(encoding="utf-8")
    toks = ss._tokens(db, dk)
    readable = ss.score(k1, toks)
    if readable != len(toks):
        print(log[-3000:])
    print("3) after start:", readable, "of", len(toks), "serials readable with K1")
    print("   ", [l.split(": ", 1)[-1] for l in log.splitlines() if "Key repair" in l or "keys found" in l][-2:])
    assert readable == len(toks), "repair failed"
    assert ss.read_store()["encryption_key"] == k1, "store not fixed"
    assert list(home.glob("fit.db.before-key-repair-*")), "no safety copy"
    print("4) store fixed, safety copy made")

    # 4) A restart keeps the same key and everything stays readable
    r = run_fit(home, "--check-key")
    assert r.returncode == 0 and ss.read_store()["encryption_key"] == k1
    assert ss.score(k1, ss._tokens(db, dk)) == len(ss._tokens(db, dk))
    assert db_key(home) == dk, "database key changed"
    print("KEY RECOVERY TEST PASSED")
    clear_store()


if __name__ == "__main__":
    main()

"""FIT command-line tool.

    docker exec -it fit-app ./entrypoint.sh backup
    docker exec -it fit-app ./entrypoint.sh list-backups
    docker exec -it fit-app ./entrypoint.sh restore /backups/fit-backup-....fit
    docker exec -it fit-app ./entrypoint.sh reset
    docker exec -it fit-app ./entrypoint.sh set-password <username>
    docker exec -it fit-app ./entrypoint.sh export [--out /backups/file.fit]
    docker exec -it fit-app ./entrypoint.sh import /backups/FIT-transfer-....fit
"""
import argparse
import getpass
import sys
from pathlib import Path

from sqlalchemy import select

from .audit import log_event
from .auth import hash_password
from .db import SessionLocal
from .models import User
from .services import backup


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="fit")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("backup", help="make a backup now")
    sub.add_parser("list-backups", help="list backup files")
    r = sub.add_parser("restore", help="restore database and photos from a backup")
    r.add_argument("file")
    r.add_argument("--yes", action="store_true")
    rs = sub.add_parser("reset", help="delete all firearms, photos, and lists")
    rs.add_argument("--yes", action="store_true")
    ex = sub.add_parser("export", help="write a password-protected transfer file (.fit)")
    ex.add_argument("--out", help="output file (default: /backups/FIT-transfer-<date>.fit)")
    im = sub.add_parser("import", help="replace everything with the contents of a transfer file")
    im.add_argument("file")
    im.add_argument("--yes", action="store_true")
    sp = sub.add_parser("set-password", help="set (or create) a login")
    sp.add_argument("username")
    sub.add_parser("unlock", help="clear every sign-in lockout (if you locked yourself out)")
    sub.add_parser("prepare-db", help="(container start) open and upgrade the encrypted database")
    a = p.parse_args(argv)

    if a.cmd == "prepare-db":
        return prepare_db()

    if a.cmd == "unlock":
        from .audit import log_event
        from .db import SessionLocal
        from .services import signin_guard
        with SessionLocal() as db:
            n = len(signin_guard.current(db))
            signin_guard.clear(db)
            log_event(db, "settings", "Sign-in lockouts cleared (command line)")
            db.commit()
        print(f"Cleared {n} lockout record(s). You can sign in again.")
    elif a.cmd == "backup":
        print(backup.run_backup("manual (command line)"))
    elif a.cmd == "list-backups":
        for f in backup.list_backups():
            print(f.name)
    elif a.cmd == "restore":
        if not a.yes and input("This REPLACES all current data. Type RESTORE: ") != "RESTORE":
            print("Cancelled.")
            return 1
        backup.restore(Path(a.file))
        print("Restore complete. Restart the container: docker restart fit-app")
    elif a.cmd == "reset":
        if not a.yes and input("Delete ALL firearms, photos and lists? Type RESET: ") != "RESET":
            print("Cancelled.")
            return 1
        print("Safety backup:", backup.run_backup("before reset (command line)"))
        with SessionLocal() as db:
            backup.reset_database(db)
            log_event(db, "reset", "Database reset from command line")
            db.commit()
        print("Database reset.")
    elif a.cmd in ("export", "import"):
        from .services import transfer
        pw = getpass.getpass("Transfer file password: ")
        with SessionLocal() as db:
            if a.cmd == "export":
                if pw != getpass.getpass("Again: "):
                    print("Passwords did not match.")
                    return 1
                out = Path(a.out) if a.out else backup.settings.backup_dir / transfer.default_filename()
                meta = transfer.export_file(db, pw, out)
                log_event(db, "transfer-export", f"Transfer file exported from command line: {out.name}")
                db.commit()
                print(f"Wrote {out} ({meta['counts'].get('firearms', 0)} firearms, "
                      f"{meta['counts'].get('photos', 0)} photos)")
            else:
                import secrets
                token = secrets.token_hex(8)
                meta = transfer.open_file(Path(a.file), pw, token)
                c = meta.get("counts", {})
                print(f"File from FIT {meta.get('app_version')} ({meta.get('edition')}), "
                      f"created {meta.get('created')}: {c.get('firearms', 0)} firearms, "
                      f"{c.get('photos', 0)} photos")
                if not a.yes and input("Replace EVERYTHING in this copy? Type REPLACE: ") != "REPLACE":
                    transfer.discard(token)
                    print("Cancelled.")
                    return 1
                transfer.apply(db, token)
                print("Import complete.")
    elif a.cmd == "set-password":
        pw = getpass.getpass("New password (10+ characters): ")
        if len(pw) < 10 or pw != getpass.getpass("Again: "):
            print("Passwords too short or did not match.")
            return 1
        with SessionLocal() as db:
            u = db.scalars(select(User).where(User.username == a.username)).first()
            if u:
                u.password_hash = hash_password(pw)
            else:
                db.add(User(username=a.username, password_hash=hash_password(pw)))
            log_event(db, "password", f"Password set for '{a.username}' from command line")
            db.commit()
        print("Password set.")
    return 0


def prepare_db() -> int:
    """Container start: open the encrypted database with FIT_DB_KEY and bring it up to date."""
    import logging
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    from .config import settings
    try:
        settings.check()
    except RuntimeError as exc:
        print(exc, file=sys.stderr)
        return 2
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    from .db import init_database
    try:
        init_database()
    except Exception as exc:  # noqa: BLE001
        if "not a database" in str(exc) or "file is encrypted" in str(exc):
            print("FIT cannot open its database: FIT_DB_KEY in .env is not the key this database was made "
                  "with. Put the original FIT_DB_KEY back (from your copy of .env) and restart. Don't delete "
                  "fit.db – without its key it can't be read, but with the key nothing is lost.", file=sys.stderr)
            return 4
        raise
    return 0


if __name__ == "__main__":
    sys.exit(main())

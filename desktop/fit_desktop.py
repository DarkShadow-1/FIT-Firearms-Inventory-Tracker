"""FIT – Firearms Inventory Tracker: desktop app (Windows, macOS, Linux).

Runs the same FIT web app on this computer only (127.0.0.1) with an encrypted SQLite database, and
shows it in a native window (Edge WebView2 on Windows, WebKit on macOS) – or, on Linux (and with
--browser), in the default web browser, where only the tab FIT opened can use it (app/desktop_gate.py).

    FIT.exe              start normally
    FIT.exe --browser    use the default web browser instead of the app window
    FIT.exe --selftest   start, exercise the main features, print a report, and exit
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import secrets
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

APP_NAME = "FIT – Firearms Inventory Tracker"
KEYRING_SERVICE = "FIT - Firearms Inventory Tracker"
SECRET_NAMES = ("session_secret", "encryption_key", "backup_password", "database_key")
EDITION = {"win32": "windows", "darwin": "mac", "android": "android"}.get(sys.platform, "linux")
KEY_STORE_NAME = {"windows": "Windows Credential Manager", "mac": "the macOS Keychain",
                  "android": "the Android Keystore"}.get(
    EDITION, "the system keyring (GNOME Keyring / KDE Wallet)")

log = logging.getLogger("fit.desktop")


# ---------------------------------------------------------------------------
# Locations and settings
# ---------------------------------------------------------------------------
def data_root() -> Path:
    if os.environ.get("FIT_DESKTOP_HOME"):
        return Path(os.environ["FIT_DESKTOP_HOME"])
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / "FIT"
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/FIT"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "FIT"


def documents_dir() -> Path:
    if os.environ.get("FIT_DOCUMENTS_DIR"):      # the Android app: the tablet's shared Documents folder
        return Path(os.environ["FIT_DOCUMENTS_DIR"])
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes
            buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
            ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf)  # CSIDL_PERSONAL
            if buf.value:
                return Path(buf.value)
        except Exception:  # noqa: BLE001
            pass
    return Path.home() / "Documents"


class DesktopConfig:
    """Small JSON settings file kept next to the database."""

    def __init__(self, root: Path):
        self.path = root / "config.json"
        self.data = {}
        if self.path.exists():
            try:
                self.data = json.loads(self.path.read_text(encoding="utf-8"))
            except ValueError:
                self.data = {}
        self.data.setdefault("backup_dir", str(documents_dir() / "FIT Backups"))
        self.data.setdefault("backup_keep", 30)
        self.save()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, indent=2), encoding="utf-8")


def _new_secrets() -> dict:
    return {"session_secret": secrets.token_hex(32), "encryption_key": secrets.token_hex(32),
            "backup_password": "-".join(secrets.token_hex(3) for _ in range(4)),
            "database_key": secrets.token_hex(32)}


class LockedDatabase(RuntimeError):
    """fit.db is encrypted and none of the stored keys opens it."""


def load_secrets(root: Path, cfg: "DesktopConfig") -> dict:
    """Find this database's secrets and make sure the encryption key matches the data.

    Candidates: the credential store (Credential Manager / Keychain), every older FIT entry found
    there, and secrets.json. The key that reads the most serial numbers wins; if serials were saved
    with more than one known key they are re-encrypted with one key (database copied first)."""
    import secret_store as ss
    candidates: list[tuple[str, dict]] = []
    try:
        cur = ss.read_store()
        if cur and cur.get("encryption_key"):
            candidates.append(("credential store", cur))
    except Exception as exc:  # noqa: BLE001
        log.warning("Reading the credential store failed: %s", exc)
    # Older layouts: separate keyring entries (1.4.0–1.4.1) and the secrets file.
    stored = ss.all_stored_values()
    old = {}
    for where, value in stored:
        for n in SECRET_NAMES:
            if n in where and n not in old:
                old[n] = value
    if old.get("encryption_key"):
        candidates.append(("older credential entries", old))
    for where, value in stored:   # any other value that could be a key
        if len(value) == 64 and all(ch in "0123456789abcdef" for ch in value):
            candidates.append((f"stored value {where}", {"encryption_key": value}))
    f = root / "secrets.json"
    if f.exists():
        try:
            candidates.append(("secrets file", json.loads(f.read_text())))
        except ValueError:
            pass

    db = root / "fit.db"
    # The database key: whichever stored key opens fit.db (it is encrypted from FIT 2.0 on).
    key_pool = []
    for _, cand in candidates:
        key_pool += [cand.get("database_key"), *(cand.get("previous_keys") or [])]
    key_pool += [v for _, v in stored if ss._is_hex_key(v)]
    db_key = None
    if db.exists() and not ss.is_plain(db) and db.stat().st_size > 0:
        db_key = ss.find_db_key(db, key_pool)
        if not db_key:
            raise LockedDatabase(str(db))
        log.info("Database is encrypted; its key was found")

    chosen = ss.choose_and_repair(db, candidates, db_key)
    if not chosen:
        if cfg.data.get("secrets_created"):
            log.error("Secrets were created before but none can be found now")
        chosen = ("new", _new_secrets())
        cfg.data["secrets_created"] = True
        cfg.save()
    source, sec = chosen
    # fill any missing secret (e.g. a bare key) from the other candidates, then new values
    for _, cand in candidates:
        for n in SECRET_NAMES:
            sec.setdefault(n, cand.get(n))
    sec = {n: sec.get(n) or _new_secrets()[n] for n in SECRET_NAMES}
    if db_key:
        sec["database_key"] = db_key          # the key that actually opens this database
    log.info("Using secrets from %s", source)
    try:
        cur = ss.read_store()
        if cur and all(cur.get(n) == sec[n] for n in SECRET_NAMES):
            os.environ["FIT_KEY_STORE"] = "store"
            return sec
        if ss.write_store(sec):
            log.info("Secrets saved to the credential store")
            os.environ["FIT_KEY_STORE"] = "store"
            return sec
        log.warning("The credential store is not available; keeping the secrets in secrets.json")
    except Exception as exc:  # noqa: BLE001
        log.warning("Could not save to the credential store: %s", exc)
    history = [k for k in dict.fromkeys(
        [*key_pool, *(c.get("encryption_key") for _, c in candidates)])
        if ss._is_hex_key(k) and k not in (sec["database_key"], sec["encryption_key"])]
    f.touch(mode=0o600, exist_ok=True)
    try:
        os.chmod(f, 0o600)
    except OSError:
        pass
    f.write_text(json.dumps({**sec, "previous_keys": history[-20:]} if history else sec))
    os.environ["FIT_KEY_STORE"] = "file"
    return sec


def media_key(database_key: str) -> str:
    """The key for photo and document files, derived from the database key (so there is nothing
    extra to keep safe, and the two always go together)."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None,
                info=b"fit-media-v1").derive(bytes.fromhex(database_key)).hex()


def secrets_saved(root: Path, sec: dict) -> bool:
    """True if the database key can be read back from where FIT keeps it (checked before encrypting)."""
    import secret_store as ss
    try:
        cur = ss.read_store()
        if cur and cur.get("database_key") == sec["database_key"]:
            return True
    except Exception:  # noqa: BLE001
        pass
    f = root / "secrets.json"
    try:
        return json.loads(f.read_text()).get("database_key") == sec["database_key"]
    except (OSError, ValueError):
        return False


def encrypt_database(root: Path, sec: dict) -> bool:
    """Make sure fit.db is encrypted. Converts a plain (pre-2.0) database once, after checking that
    its key is safely stored. Returns True if FIT should open the database with the key."""
    import secret_store as ss
    db = root / "fit.db"
    plain_copies = [p for p in root.glob("fit.db.before-*") if ss.is_plain(p)]
    if not (db.exists() and db.stat().st_size > 0):
        db.unlink(missing_ok=True)
        if not secrets_saved(root, sec):
            log.error("The database key could not be stored; FIT will use an unencrypted database")
            return False
        return True                      # new database: SQLCipher creates it encrypted
    if not ss.is_plain(db) and not plain_copies:
        return True
    if not secrets_saved(root, sec):
        log.error("The database key could not be stored; the database stays unencrypted for now")
        return ss.opens(db, sec["database_key"]) if not ss.is_plain(db) else False
    for p in ([db] if ss.is_plain(db) else []) + plain_copies:   # also old safety copies
        try:
            t = time.time()
            counts = ss.encrypt_file(p, sec["database_key"])
            log.info("Encrypted %s (%d tables, %d rows) in %.2fs", p.name, len(counts),
                     sum(counts.values()), time.time() - t)
        except Exception as exc:  # noqa: BLE001
            log.error("Encrypting %s failed – it was left unchanged: %s", p.name, exc)
            if p == db:
                return False
    return True


def locked_database(root: Path) -> bool:
    """fit.db is encrypted but its key can't be found. Ask whether to start with an empty database
    (the locked one is kept, renamed). Returns True to start fresh, False to quit."""
    store = KEY_STORE_NAME
    text = ("FIT can't open your database: it is encrypted, and its key is missing from "
            f"{store}.\n\nIf you just clicked Deny on a Keychain or security prompt, choose Quit and "
            "start FIT again.\n\nOtherwise choose Start fresh: FIT keeps the locked database and its photos (renamed "
            "fit.db.locked-…) and opens an empty one. Then restore your latest backup with "
            "Admin → Transfer → Import, using the backup password you wrote down.")
    if os.environ.get("FIT_LOCKED_DB_ACTION") in ("fresh", "quit"):     # tests
        fresh = os.environ["FIT_LOCKED_DB_ACTION"] == "fresh"
    else:
        fresh = ask_box(text, "Start fresh", "Quit")
    if not fresh:
        return False
    stamp = time.strftime("%Y%m%d-%H%M%S")
    for extra in ("", "-wal", "-shm"):
        p = root / ("fit.db" + extra)
        if p.exists():
            p.rename(root / f"fit.db.locked-{stamp}{extra}")
    media = root / "data" / "media"           # its photos and documents are locked with the same key
    if media.exists():
        media.rename(root / "data" / f"media.locked-{stamp}")
    log.warning("Locked database kept as fit.db.locked-%s (photos: data/media.locked-%s); "
                "starting with an empty database", stamp, stamp)
    return True


def bundled_browser() -> str | None:
    """The PDF engine shipped inside the app (Chrome headless shell), if there is one.
    Edge or Chrome are used if it's missing or fails (see app/services/pdf.py)."""
    exe_dir = Path(sys.executable).resolve().parent
    bases = [exe_dir.parent / "Resources" / "pdf-engine",           # FIT.app/Contents/Resources
             exe_dir / "pdf-engine",                                 # Windows: next to FIT.exe
             Path(__file__).resolve().parent / "vendor"]             # running from source
    base = next((b for b in bases if b.exists()), None)
    if base is None:
        return None
    for dirpath, _dirs, files in os.walk(base, followlinks=True):
        for name in ("chrome-headless-shell", "chrome-headless-shell.exe", "headless_shell"):
            if name in files:
                p = Path(dirpath) / name
                if not os.access(p, os.X_OK):
                    try:
                        p.chmod(p.stat().st_mode | 0o111)
                    except OSError:
                        continue
                return str(p)
    return None


def configure_environment(root: Path) -> DesktopConfig:
    """Must run before any `app` module is imported (they read settings at import)."""
    root.mkdir(parents=True, exist_ok=True)
    cfg = DesktopConfig(root)
    try:
        sec = load_secrets(root, cfg)
    except LockedDatabase:
        if not locked_database(root):
            raise SystemExit(0)
        sec = load_secrets(root, cfg)
    encrypted = encrypt_database(root, sec)
    db = (root / "fit.db").as_posix()
    os.environ.update({
        "DATABASE_URL": f"sqlite:///{db}",
        "FIT_DATA_DIR": str(root / "data"),
        "FIT_BACKUP_DIR": cfg.data["backup_dir"],
        "FIT_BACKUP_KEEP": str(cfg.data["backup_keep"]),
        "FIT_EDITION": EDITION,
        "FIT_PDF_ENGINE": "chromium",
        "FIT_SECURE_COOKIES": "false",
        "FIT_SESSION_SECRET": sec["session_secret"],
        "FIT_ENCRYPTION_KEY": sec["encryption_key"],
        "FIT_BACKUP_PASSWORD": sec["backup_password"],
        "FIT_DESKTOP_TOKEN": secrets.token_urlsafe(24),
        "FIT_DESKTOP_CONFIG": str(cfg.path),
    })
    if encrypted:
        os.environ["FIT_DB_KEY"] = sec["database_key"]
        os.environ["FIT_MEDIA_KEY"] = media_key(sec["database_key"])     # photos and documents
    else:
        os.environ.pop("FIT_DB_KEY", None)
        os.environ.pop("FIT_MEDIA_KEY", None)
    log.info("Database encryption: %s; photos and documents: %s",
             "on (SQLCipher)" if encrypted else "OFF", "encrypted" if encrypted else "NOT encrypted")
    browser = bundled_browser()
    if browser and not os.environ.get("FIT_BROWSER"):
        os.environ["FIT_BROWSER"] = browser
        log.info("PDF engine: %s", browser)
    os.environ.setdefault("FIT_BACKUPS_ENABLED", "true")
    return cfg


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# ---------------------------------------------------------------------------
# Local server
# ---------------------------------------------------------------------------
class LocalServer:
    def __init__(self):
        import uvicorn
        from app.main import app
        self.port = free_port()
        self.url = f"http://127.0.0.1:{self.port}"
        config = uvicorn.Config(app, host="127.0.0.1", port=self.port, log_config=None,
                                log_level="warning", access_log=False, lifespan="on")
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, name="fit-server", daemon=True)

    def start(self, timeout: float = 30) -> None:
        self.thread.start()
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(self.url + "/healthz", timeout=2) as r:
                    if r.status == 200:
                        return
            except OSError:
                time.sleep(0.2)
        raise RuntimeError("FIT's local server did not start.")

    def stop(self) -> None:
        self.server.should_exit = True
        self.thread.join(timeout=10)

    def fetch(self, path: str, data: bytes = None) -> bytes:
        req = urllib.request.Request(self.url + path, data=data,
                                     headers={"X-FIT-Desktop": os.environ["FIT_DESKTOP_TOKEN"]})
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                return r.read()
        except urllib.error.HTTPError as exc:   # show FIT's own message, not just "HTTP Error 500"
            body = exc.read().decode("utf-8", "replace").strip()
            raise RuntimeError(body[:600] if body and not body.lstrip().startswith("<") else str(exc)) from None


# ---------------------------------------------------------------------------
# Bridge: native dialogs for the web pages (window.pywebview.api.*)
# ---------------------------------------------------------------------------
class Bridge:
    def __init__(self, server: LocalServer, cfg: DesktopConfig):
        self._server = server
        self._cfg = cfg
        self._window = None

    def quit(self):
        """Quit on the menu bar: close the window; FIT then stops its server and exits."""
        log.info("Quit chosen on the menu bar")
        w = getattr(self, "_window", None)
        if w is not None:
            loaded = getattr(self, "_loaded", None)

            def close():
                # a window that is still loading can ignore being closed (seen on Intel Macs)
                if loaded is not None:
                    loaded.wait(15)
                time.sleep(0.3)                        # let this call return to the page first
                w.destroy()
            threading.Thread(target=close, name="fit-quit", daemon=True).start()
        return True

    def bridge_ready(self, path: str = ""):
        """Called by fit.js once the window's JavaScript bridge works (logged once)."""
        if not getattr(self, "_bridge_logged", False):
            self._bridge_logged = True
            log.info("JS bridge ready (%s)", path)
            if os.environ.get("FIT_WINDOW_TEST_QUIT"):      # the build's window test: use Quit
                self.quit()
        return True

    def _dialog(self, kind, **kw):
        import webview
        fd = getattr(webview, "FileDialog", None)       # pywebview 6 names (older: SAVE_DIALOG…)
        kinds = {"save": fd.SAVE if fd else webview.SAVE_DIALOG, "folder": fd.FOLDER if fd else webview.FOLDER_DIALOG}
        result = self._window.create_file_dialog(kinds[kind], **kw)
        if not result:
            return None
        return result if isinstance(result, str) else result[0]

    def save_url(self, url: str, filename: str):
        """Save what `url` returns to a file the user chooses. Returns the path or None."""
        ext = Path(filename).suffix.lstrip(".").lower() or "pdf"
        names = {"pdf": "PDF document", "zip": "ZIP file", "xlsx": "Excel workbook",
                 "csv": "CSV file", "fit": "FIT transfer file"}
        path = self._dialog("save", save_filename=filename,
                            file_types=(f"{names.get(ext, ext.upper())} (*.{ext})", "All files (*.*)"))
        if not path:
            return None
        sep = "&" if "?" in url else "?"
        Path(path).write_bytes(self._server.fetch(url + sep + "dl=1"))
        return path

    def save_folder(self, list_url: str):
        """Save every file in a report list into a folder the user chooses."""
        folder = self._dialog("folder")
        if not folder:
            return None
        items = json.loads(self._server.fetch(list_url))
        for it in items:
            (Path(folder) / it["filename"]).write_bytes(self._server.fetch(it["url"]))
        return {"folder": folder, "count": len(items)}

    def export_transfer(self, password: str, filename: str):
        from app.audit import log_event
        from app.db import SessionLocal
        from app.services import transfer
        path = self._dialog("save", save_filename=filename,
                            file_types=("FIT transfer file (*.fit)", "All files (*.*)"))
        if not path:
            return None
        with SessionLocal() as db:
            meta = transfer.export_file(db, password, Path(path))
            log_event(db, "transfer-export", f"Transfer file exported: {Path(path).name}")
            db.commit()
        return {"path": path, "size": Path(path).stat().st_size,
                "firearms": meta["counts"].get("firearms", 0)}

    def print_pdf(self, url: str, filename: str):
        """Mac: the app window can't show a print dialog, so open the PDF in Preview
        (choose the printer there). Returns the file path."""
        folder = data_root() / "print"
        folder.mkdir(parents=True, exist_ok=True)
        for old in folder.glob("*.pdf"):
            try:
                if time.time() - old.stat().st_mtime > 3600:
                    old.unlink()
            except OSError:
                pass
        path = folder / (Path(filename).name or "FIT.pdf")
        path.write_bytes(self._server.fetch(url))
        if sys.platform == "darwin":
            import subprocess
            subprocess.Popen(["open", "-a", "Preview", str(path)])
        elif sys.platform == "win32":
            os.startfile(str(path), "print")  # noqa: S606
        return str(path)

    def choose_folder(self):
        return self._dialog("folder")

    def open_url(self, url: str):
        """A link to GitHub (FIT's update download or release page): open it in the web browser."""
        if not str(url).startswith("https://github.com/"):
            return False
        open_in_browser(url)
        return True

    def open_folder(self, path: str):
        p = Path(path)
        if not p.exists():
            return False
        if sys.platform == "win32":
            os.startfile(str(p))  # noqa: S606
        elif sys.platform == "darwin":
            import subprocess
            subprocess.Popen(["open", str(p)])
        return True


# ---------------------------------------------------------------------------
# Single instance
# ---------------------------------------------------------------------------
def running_info(root: Path) -> dict | None:
    """The FIT already running for this user (from running.json), if it answers."""
    lock = root / "running.json"
    if lock.exists():
        try:
            info = json.loads(lock.read_text())
            with urllib.request.urlopen(f"http://127.0.0.1:{info['port']}/healthz", timeout=2):
                return info
        except (OSError, ValueError, KeyError):
            pass
    return None


def already_running(root: Path) -> bool:
    return running_info(root) is not None


def reopen_running(info: dict) -> bool:
    """Browser mode: ask the running FIT for a new one-time link and open it in the browser."""
    if not info.get("browser") or not info.get("token"):
        return False
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{info['port']}/desktop/new-link",
                                     headers={"X-FIT-Desktop": info["token"]})
        with urllib.request.urlopen(req, timeout=5) as r:
            path = r.read().decode().strip()
        open_in_browser(f"http://127.0.0.1:{info['port']}{path}")
        return True
    except (OSError, ValueError) as exc:
        log.warning("Could not open a new tab for the running FIT: %s", exc)
        return False


def open_in_browser(url: str) -> None:
    import webbrowser
    log.info("Opening the web browser")
    if not webbrowser.open(url):
        message_box("FIT is running, but no web browser could be opened.\n\nOpen this address in your "
                    f"browser (it works once, for 2 minutes):\n\n{url}")


def write_running(root: Path, info: dict) -> None:
    f = root / "running.json"
    f.touch(mode=0o600, exist_ok=True)
    try:
        os.chmod(f, 0o600)              # holds the launcher's secret (browser mode: new tabs)
    except OSError:
        pass
    f.write_text(json.dumps(info))


def linux_menu_entry() -> None:
    """Linux AppImage: add (or update) FIT in the applications menu, pointing at this AppImage."""
    appimage = os.environ.get("APPIMAGE")
    if not sys.platform.startswith("linux") or not appimage or os.environ.get("FIT_NO_MENU_ENTRY"):
        return
    try:
        share = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
        icon_src = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / "fit.png"
        if not icon_src.exists():
            icon_src = Path(__file__).resolve().parent / "fit.png"
        icon = share / "icons/hicolor/512x512/apps/fit-firearms-inventory.png"
        if icon_src.exists() and (not icon.exists() or icon.stat().st_size != icon_src.stat().st_size):
            icon.parent.mkdir(parents=True, exist_ok=True)
            icon.write_bytes(icon_src.read_bytes())
        entry = share / "applications/fit-firearms-inventory.desktop"
        quoted = '"' + appimage.replace("\\", "\\\\").replace('"', '\\"') + '"'
        text = ("[Desktop Entry]\nType=Application\nName=FIT – Firearms Inventory Tracker\n"
                "GenericName=Firearms inventory\nComment=Catalog firearms, ammo and accessories\n"
                f"Exec={quoted}\nIcon=fit-firearms-inventory\nTerminal=false\n"
                "Categories=Office;Database;\nStartupNotify=false\n")
        if not entry.exists() or entry.read_text(encoding="utf-8") != text:
            entry.parent.mkdir(parents=True, exist_ok=True)
            entry.write_text(text, encoding="utf-8")
            log.info("Menu entry written: %s", entry)
    except OSError as exc:
        log.warning("Could not add FIT to the applications menu: %s", exc)


def _linux_dialog(args: list[str]) -> int | None:
    """Run zenity or kdialog (whichever this desktop has). None if neither is installed."""
    import shutil
    import subprocess
    tool = shutil.which(args[0])
    if not tool:
        return None
    try:
        return subprocess.run([tool, *args[1:]], capture_output=True, timeout=3600).returncode
    except (OSError, subprocess.SubprocessError):
        return None


def message_box(text: str, title: str = APP_NAME) -> None:
    if sys.platform.startswith("linux"):
        if _linux_dialog(["zenity", "--info", f"--title={title}", f"--text={text}", "--no-markup"]) is None \
                and _linux_dialog(["kdialog", "--title", title, "--msgbox", text]) is None:
            _linux_dialog(["notify-send", title, text])
        print(text, file=sys.stderr)
        return
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, title, 0x40)
    elif sys.platform == "darwin":
        import subprocess
        esc = text.replace("\\", "\\\\").replace('"', '\\"')
        subprocess.run(["osascript", "-e", f'display dialog "{esc}" with title "{title}" '
                        'buttons {"OK"} default button "OK"'], capture_output=True)
    else:
        print(text, file=sys.stderr)


def ask_box(text: str, yes: str, no: str, title: str = APP_NAME) -> bool:
    """Two-button question. True for `yes`."""
    if sys.platform == "win32":
        import ctypes
        text = text + f"\n\nYes = {yes}    No = {no}"
        return ctypes.windll.user32.MessageBoxW(None, text, title, 0x04 | 0x30) == 6   # MB_YESNO, IDYES
    if sys.platform == "darwin":
        import subprocess
        esc = text.replace("\\", "\\\\").replace('"', '\\"')
        r = subprocess.run(["osascript", "-e", f'display dialog "{esc}" with title "{title}" '
                            f'buttons {{"{no}", "{yes}"}} default button "{no}" with icon caution'],
                           capture_output=True, text=True)
        return f"button returned:{yes}" in r.stdout
    rc = _linux_dialog(["zenity", "--question", f"--title={title}", f"--text={text}", "--no-markup",
                        f"--ok-label={yes}", f"--cancel-label={no}", "--icon-name=dialog-warning"])
    if rc is None:
        rc = _linux_dialog(["kdialog", "--title", title, "--yes-label", yes, "--no-label", no,
                            "--warningyesno", text])
    if rc is None:
        print(text + f"\n(No dialog program found – choosing {no}.)", file=sys.stderr)
        return False
    return rc == 0


# ---------------------------------------------------------------------------
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="FIT")
    ap.add_argument("--browser", action="store_true", help="open in the default web browser")
    ap.add_argument("--selftest", action="store_true", help="test the app and exit")
    ap.add_argument("--check-key", action="store_true",
                    help="find and check the keys (repairing if needed), encrypt anything not yet encrypted, then exit")
    args = ap.parse_args(argv)

    root = data_root()
    root.mkdir(parents=True, exist_ok=True)
    if args.selftest and sys.stdout:  # (a windowed .exe has no console)
        logging.getLogger().addHandler(logging.StreamHandler(sys.stdout))

    if args.check_key:
        configure_environment(root)
        from app.services import media
        media.encrypt_all_media()        # as at a normal start
        return 0

    browser_mode = args.browser or EDITION == "linux"
    if not args.selftest:
        info = running_info(root)
        if info:
            log.info("Another FIT is already running")
            if not reopen_running(info):
                message_box("FIT is already open.")
            return 0
    if browser_mode and not args.selftest:
        os.environ["FIT_DESKTOP_BROWSER"] = "1"      # only the tab FIT opens may use it

    log.info("Loading settings and secrets")
    cfg = configure_environment(root)
    log.info("Preparing database")
    from app.db import init_database
    init_database()
    logging.getLogger("alembic").setLevel(logging.WARNING)
    log.info("Starting local server")
    server = LocalServer()
    server.start()
    write_running(root, {"port": server.port, "pid": os.getpid(), "browser": browser_mode,
                         "token": os.environ["FIT_DESKTOP_TOKEN"]})
    log.info("FIT desktop started on %s (data: %s)", server.url, root)
    try:
        if args.selftest:
            from selftest import run
            return run(server, cfg)
        if not browser_mode:
            try:
                return run_window(server, cfg)
            except Exception as exc:  # noqa: BLE001 – no window possible: use the browser instead
                log.exception("The app window could not open (%s); using the web browser", exc)
                os.environ["FIT_DESKTOP_BROWSER"] = "1"
                from app import desktop_gate
                from app.config import settings as app_settings
                app_settings.desktop_browser = True
                write_running(root, {"port": server.port, "pid": os.getpid(), "browser": True,
                                     "token": os.environ["FIT_DESKTOP_TOKEN"]})
        return run_browser(server)
    finally:
        (root / "running.json").unlink(missing_ok=True)
        server.stop()


def run_browser(server: "LocalServer") -> int:
    """Browser mode: open a one-time link, then run until Quit (or the system stops FIT)."""
    import signal
    from app import desktop_gate
    done = threading.Event()
    desktop_gate.set_quit_handler(done.set)
    for sig in (signal.SIGTERM, signal.SIGINT, getattr(signal, "SIGHUP", None)):
        if sig is not None:
            try:
                signal.signal(sig, lambda *_: done.set())
            except (ValueError, OSError):
                pass
    linux_menu_entry()
    open_in_browser(server.url + desktop_gate.new_link())
    import faulthandler
    faulthandler.cancel_dump_traceback_later()
    while not done.wait(1):
        pass
    log.info("Quit – FIT is closing")
    return 0


def use_bundled_dotnet() -> None:
    """Windows on ARM: the app window needs .NET; FIT ships its own copy (desktop/get_dotnet.py), because
    pythonnet's .NET Framework loader has no ARM64 version. Nothing is installed on the PC."""
    if sys.platform != "win32" or os.environ.get("PYTHONNET_RUNTIME"):
        return
    exe_dir = Path(sys.executable).resolve().parent
    for base in (exe_dir / "dotnet", Path(__file__).resolve().parent / "dotnet"):
        cfg = base / "fit.runtimeconfig.json"
        if cfg.exists():
            os.environ["PYTHONNET_RUNTIME"] = "coreclr"
            os.environ["PYTHONNET_CORECLR_RUNTIME_CONFIG"] = str(cfg)
            os.environ["PYTHONNET_CORECLR_DOTNET_ROOT"] = str(base)
            log.info("Using FIT's own .NET runtime: %s", base)
            # .NET Framework loads these with System.dll; on .NET 10 pywebview needs them loaded first
            import clr
            for name in ("Microsoft.Win32.SystemEvents", "System.Drawing.Primitives", "System.Drawing.Common",
                         "System.Drawing", "System.Windows.Forms.Primitives", "System.Windows.Forms",
                         "System.ComponentModel.Primitives", "System.ComponentModel.TypeConverter",
                         "System.Collections.Specialized", "System.Runtime.InteropServices"):
                try:
                    clr.AddReference(name)
                except Exception as exc:  # noqa: BLE001
                    log.warning(".NET: could not load %s: %s", name, exc)
            return


def run_window(server: "LocalServer", cfg: "DesktopConfig") -> int:
    log.info("Opening window")
    use_bundled_dotnet()
    import webview
    log.info("pywebview %s loaded", getattr(webview, "__version__", "?"))
    bridge = Bridge(server, cfg)
    window = webview.create_window(APP_NAME, server.url, js_api=bridge, width=1320,
                                   height=900, min_size=(900, 600), text_select=True,
                                   draggable=True)   # drag photos into the datasheet slots
    bridge._window = window
    bridge._loaded = threading.Event()
    from app import desktop_gate
    desktop_gate.set_quit_handler(bridge.quit)       # e.g. Admin → Updates → Install now closes FIT

    def _loaded():
        import faulthandler
        faulthandler.cancel_dump_traceback_later()
        log.info("Window loaded %s", window.get_current_url())
        bridge._loaded.set()
    window.events.loaded += _loaded
    webview.start(private_mode=True)
    return 0


_fault_file = None


def _clean_linux_environment() -> None:
    """Linux build: programs FIT starts (the web browser, xdg-open, the PDF engine) must use the
    system's libraries, not the ones bundled with FIT (PyInstaller sets LD_LIBRARY_PATH)."""
    if not (sys.platform.startswith("linux") and getattr(sys, "frozen", False)):
        return
    orig = os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
    if orig:
        os.environ["LD_LIBRARY_PATH"] = orig
    else:
        os.environ.pop("LD_LIBRARY_PATH", None)


def _early_logging() -> None:
    """Log from the very first moment, so a failed start always leaves a trace."""
    root = data_root()
    root.mkdir(parents=True, exist_ok=True)
    if os.name == "posix":
        try:
            os.chmod(root, 0o700)            # the database, photos and logs: this user only
        except OSError:
            pass
    # If start-up ever hangs, write where every thread is stuck (diagnostics only).
    import faulthandler
    global _fault_file
    _fault_file = open(root / "fit-hang.log", "w", encoding="utf-8")
    faulthandler.dump_traceback_later(40, exit=False, file=_fault_file)
    handlers = [logging.FileHandler(root / "fit.log", encoding="utf-8")]
    logging.basicConfig(level=logging.INFO, handlers=handlers, force=True,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    log.info("FIT starting: %s frozen=%s args=%s", sys.executable,
             getattr(sys, "frozen", False), sys.argv[1:])


if __name__ == "__main__":
    _clean_linux_environment()
    _early_logging()
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    if not getattr(sys, "frozen", False):
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001
        logging.exception("FIT failed to start")
        message_box(f"FIT could not start:\n\n{exc}\n\nDetails are in fit.log in {data_root()}")
        sys.exit(1)

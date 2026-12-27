"""FIT on Android: start the same FIT server as the desktop apps, inside the app (127.0.0.1).

Called from MainActivity: start(source_dir, data_dir, documents_dir, host, selftest) -> the
one-time link the app's WebView opens. Only that WebView gets FIT's cookie (app/desktop_gate.py),
so other apps on the tablet cannot use FIT's server even though it listens on 127.0.0.1.

The pages' Save / Export / Print / folder buttons use the same bridge as the desktop apps
(window.pywebview.api.*); bridge_call() answers them with Android's own dialogs through `host`
(Host.java). Keys are kept sealed by the Android Keystore (AndroidKeystore below).
"""
import json
import logging
import os
import sys
import tempfile
import threading
from pathlib import Path

import keyring.backend
import keyring.errors

log = logging.getLogger("fit.android")
_server = None
_host = None
_lock = threading.Lock()
_data_dir: Path = None

MIME = {"pdf": "application/pdf", "zip": "application/zip", "csv": "text/csv",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "fit": "application/octet-stream", "jpg": "image/jpeg", "png": "image/png"}


def _mime(name: str) -> str:
    return MIME.get(name.rsplit(".", 1)[-1].lower(), "application/octet-stream")


# ---------------------------------------------------------------------------------------------
# Keys: a keyring backend whose values are sealed with an Android Keystore key
# ---------------------------------------------------------------------------------------------
class AndroidKeystore(keyring.backend.KeyringBackend):
    """Values sealed with an AES-256 key held by the Android Keystore (see SecretBox.java).
    The sealed values are kept in FIT's private app storage; without the Keystore key – which
    never leaves the tablet's secure hardware – they cannot be opened."""
    priority = 10

    @staticmethod
    def _file() -> Path:
        return _data_dir / "keystore-secrets.json"

    def _load(self) -> dict:
        try:
            return json.loads(self._file().read_text())
        except (OSError, ValueError):
            return {}

    def _save(self, data: dict) -> None:
        f = self._file()
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(data))
        os.chmod(tmp, 0o600)
        os.replace(tmp, f)

    def get_password(self, service, username):
        sealed = self._load().get(f"{service}|{username}")
        if not sealed:
            return None
        return str(_host.open(sealed))

    def set_password(self, service, username, password):
        data = self._load()
        data[f"{service}|{username}"] = str(_host.seal(password))
        self._save(data)
        if self.get_password(service, username) != password:      # check it reads back
            raise keyring.errors.PasswordSetError("The Android Keystore did not keep the value")

    def delete_password(self, service, username):
        data = self._load()
        if data.pop(f"{service}|{username}", None) is None:
            raise keyring.errors.PasswordDeleteError("not found")
        self._save(data)


def _retire_secrets_file(root: Path) -> None:
    """Keys moved to the Keystore: remove the plain secrets.json of an earlier test build."""
    f = root / "secrets.json"
    if not f.exists() or os.environ.get("FIT_KEY_STORE") != "store":
        return
    import secret_store as ss
    try:
        old = json.loads(f.read_text())
        cur = ss.read_store() or {}
        prev = [k for k in [*(cur.get("previous_keys") or []), *(old.get("previous_keys") or []),
                            old.get("database_key"), old.get("encryption_key")]
                if k and k not in (cur.get("database_key"), cur.get("encryption_key"))]
        if prev:
            ss.write_store({**cur, "previous_keys": list(dict.fromkeys(prev))})
        if ss.read_store().get("database_key") == cur.get("database_key"):
            f.unlink()
            log.info("Keys moved from secrets.json to the Android Keystore")
    except Exception as exc:  # noqa: BLE001
        log.warning("Could not retire secrets.json: %s", exc)


# ---------------------------------------------------------------------------------------------
# PDFs: Android's web engine prints FIT's report pages to PDF files
# ---------------------------------------------------------------------------------------------
def _android_pdf(html_path: str, pdf_path: str) -> None:
    with open(html_path, encoding="utf-8") as fh:
        head = fh.read(4000)
    landscape = "landscape" in head
    _host.makePdf(html_path, pdf_path, landscape)


# ---------------------------------------------------------------------------------------------
def start(source_dir: str, data_dir: str, documents_dir: str, host, selftest: bool = False) -> str:
    global _server, _host, _data_dir
    with _lock:
        if _server is None:
            _host = host
            _data_dir = Path(data_dir)
            _data_dir.mkdir(parents=True, exist_ok=True)
            sys.path[:0] = [source_dir, os.path.join(source_dir, "desktop")]
            logging.basicConfig(level=logging.INFO, stream=sys.stderr,
                                format="%(name)s: %(message)s", force=True)
            os.environ["FIT_DESKTOP_HOME"] = data_dir
            os.environ["FIT_DESKTOP_BROWSER"] = "1"     # only FIT's own WebView may use the server
            # cryptography's OpenSSL is built without the legacy algorithms (FIT does not use them)
            os.environ["CRYPTOGRAPHY_OPENSSL_NO_LEGACY"] = "1"
            os.environ["PYTHON_KEYRING_BACKEND"] = "fit_android.AndroidKeystore"
            os.environ["FIT_DOCUMENTS_DIR"] = _documents(documents_dir, data_dir)
            os.environ["TMPDIR"] = str(host.cacheDir())
            tempfile.tempdir = None
            if selftest:
                os.environ["FIT_EXPECT_KEY_STORE"] = "store"
            import fit_desktop as fd
            log.info("FIT %s on Android %s (%s)", _version(source_dir), _android_release(), fd.EDITION)
            cfg = fd.configure_environment(Path(data_dir))
            _retire_secrets_file(Path(data_dir))
            from app.services import pdf
            pdf.EXTERNAL_ENGINE = _android_pdf
            from app.services import updater           # Admin → Updates → Install now (4.0)
            updater.ANDROID_DIR = str(host.openDir())
            updater.ANDROID_INSTALL = lambda apk: bool(_host.installApk(apk))
            _announce_backups()
            from app.db import init_database
            init_database()
            logging.getLogger("alembic").setLevel(logging.WARNING)
            server = fd.LocalServer()
            server.start(timeout=180)
            _server = server
            log.info("FIT is running on %s (data: %s; backups: %s)", server.url, data_dir,
                     cfg.data.get("backup_dir"))
            if selftest:
                threading.Thread(target=_selftest, args=(server, cfg), name="fit-selftest",
                                 daemon=True).start()
        from app import desktop_gate
        desktop_gate.set_quit_handler(lambda: _host.quit())     # Quit: close the app's screen
        return _server.url + desktop_gate.new_link()


def _announce_backups() -> None:
    """After each backup, tell Android's media index which backup files were added or removed
    (files written straight to Documents otherwise may not show in some Files apps or over USB)."""
    from app.services import backup
    original = backup.run_backup

    def run_backup(*a, **kw):
        before = {str(p) for p in backup.list_backups()}
        try:
            return original(*a, **kw)
        finally:
            try:
                after = {str(p) for p in backup.list_backups()}
                changed = sorted((after - before) | (before - after))
                if changed:
                    _host.scanFiles(changed)
            except Exception as exc:  # noqa: BLE001
                log.warning("Could not announce the backup files: %s", exc)
    backup.run_backup = run_backup


def _documents(public: str, private: str) -> str:
    """The tablet's shared Documents folder (backups survive uninstalling the app), if FIT may
    write there; otherwise FIT's private storage."""
    try:
        p = Path(public)
        p.mkdir(parents=True, exist_ok=True)
        t = p / ".fit-write-test"
        t.write_text("ok")
        t.unlink()
        return str(p)
    except OSError as exc:
        log.warning("Cannot write to %s (%s); backups stay in FIT's private storage", public, exc)
        return str(Path(private) / "Documents")


# ---------------------------------------------------------------------------------------------
# The pages' bridge (window.pywebview.api.*)
# ---------------------------------------------------------------------------------------------
def bridge_call(method: str, args_json: str) -> str:
    fn = getattr(Bridge, method, None)
    if method.startswith("_") or fn is None:
        raise ValueError(f"unknown bridge call {method}")
    return json.dumps(fn(*json.loads(args_json or "[]")))


def _write_uri(uri: str, data: bytes) -> None:
    fd = int(_host.openFd(uri, "w"))
    with os.fdopen(fd, "wb") as f:
        f.write(data)


def _fetch(url: str) -> bytes:
    sep = "&" if "?" in url else "?"
    return _server.fetch(url + sep + "dl=1")


class Bridge:
    @staticmethod
    def bridge_ready(path=""):
        log.info("JS bridge ready (%s)", path)
        return True

    @staticmethod
    def save_url(url, filename):
        uri = _host.pickSave(filename, _mime(filename))
        if uri is None:
            return None
        _write_uri(str(uri), _fetch(url))
        return str(_host.displayName(uri))

    @staticmethod
    def open_document(url, filename, mime=""):
        """Tapping a firearm's document: show it in a viewer app (decrypted copy in FIT's private
        cache, deleted after an hour); the Save screen if no app can open it."""
        import mimetypes
        import secrets as _secrets
        safe = Path(filename).name or "document"
        folder = Path(str(_host.openDir())) / _secrets.token_hex(8)
        folder.mkdir(parents=True)
        f = folder / safe
        f.write_bytes(_server.fetch(url))
        os.chmod(f, 0o600)
        kind = (mime if mime and mime != "application/octet-stream" else None) \
            or mimetypes.guess_type(safe)[0] or "application/octet-stream"
        if _host.openFile(str(f), kind):
            return safe
        f.unlink(missing_ok=True)
        return Bridge.save_url(url, filename)

    @staticmethod
    def save_folder(list_url):
        tree = _host.pickTree()
        if tree is None:
            return None
        items = json.loads(_server.fetch(list_url))
        for it in items:
            doc = _host.createInTree(tree, it["filename"], _mime(it["filename"]))
            _write_uri(str(doc), _server.fetch(it["url"]))
        return {"folder": str(_host.treeLabel(tree)), "count": len(items)}

    @staticmethod
    def export_transfer(password, filename):
        from app.audit import log_event
        from app.db import SessionLocal
        from app.services import transfer
        uri = _host.pickSave(filename, "application/octet-stream")
        if uri is None:
            return None
        name = str(_host.displayName(uri))
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "transfer.fit"
            with SessionLocal() as db:
                meta = transfer.export_file(db, password, out)
                log_event(db, "transfer-export", f"Transfer file exported: {name}")
                db.commit()
            size = out.stat().st_size
            _write_uri(str(uri), out.read_bytes())
        return {"path": name, "size": size, "firearms": meta["counts"].get("firearms", 0)}

    @staticmethod
    def print_url(url, filename=""):
        _host.printUrl(_server.url + url, filename)
        return True

    @staticmethod
    def open_url(url):
        """A link to GitHub (the update's .apk or the release page): open it in the web browser,
        which downloads the .apk; tapping it then installs the update over this app."""
        if not str(url).startswith("https://github.com/"):
            return False
        return bool(_host.openUrl(str(url)))

    @staticmethod
    def choose_folder():
        tree = _host.pickTree()
        if tree is None:
            return None
        path = _host.treeToPath(tree)
        if path is None:
            raise ValueError("Choose a folder inside Documents or Download on the tablet's own "
                             "storage – Android lets FIT save backups there.")
        return str(path)

    @staticmethod
    def open_folder(path):
        return bool(_host.openFolder(path))

    @staticmethod
    def quit():
        _host.quit()
        return True


# ---------------------------------------------------------------------------------------------
def _selftest(server, cfg) -> None:
    from selftest import run
    try:
        run(server, cfg)
    except Exception:  # noqa: BLE001
        log.exception("Self-test crashed")
        print("RESULT: FAILED (crashed)", flush=True)
    sys.stdout.flush()


def _version(source_dir: str) -> str:
    import re
    m = re.search(r'__version__\s*=\s*"([^"]+)"', Path(source_dir, "app", "__init__.py").read_text())
    return m.group(1) if m else "?"


def _android_release() -> str:
    try:
        from java import jclass
        return jclass("android.os.Build$VERSION").RELEASE
    except Exception:  # noqa: BLE001
        return "?"

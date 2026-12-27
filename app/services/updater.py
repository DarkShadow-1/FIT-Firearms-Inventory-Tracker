"""Install an update from inside the app (FIT 4.0): Admin → Updates → Install now.

    1. a backup ("before updating to x.y.z") – nothing happens if it fails
    2. download the release file for this device from FIT's GitHub Releases page
    3. check it: its SHA-256 must match the digest GitHub publishes for the file
    4. hand it to the system and close FIT:
         Windows – the installer runs quietly over the old version and starts FIT again
         Mac     – a small helper waits for FIT to close, replaces FIT.app and opens it again
         Linux   – the new AppImage is put next to the old one, started, and the old one removed
         Android – Android's own install screen opens ("Update"); FIT starts again from the icon
    Docker can't replace its own container: Admin shows how to update instead.

Only files from FIT's own Releases page are accepted, and only with a matching digest.
"""
import hashlib
import logging
import os
import platform
import shlex
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

from .. import __version__
from ..config import settings
from . import updates

log = logging.getLogger("fit.updater")

# Downloads must come from here (the tests point it at a local server)
ALLOWED_PREFIX = os.environ.get("FIT_UPDATE_DOWNLOAD_PREFIX",
                                f"https://github.com/{updates.REPO}/releases/download/")
ANDROID_INSTALL = None        # set by the Android app: fn(apk_path) -> bool (opens Android's installer)
ANDROID_DIR = None            # set by the Android app: a folder its installer can read from
_state = {"status": "idle", "message": "", "done": 0, "total": 0, "version": ""}
_lock = threading.Lock()


def state() -> dict:
    return dict(_state)


def _set(**kw):
    _state.update(kw)


def _digest(asset: dict) -> str:
    d = (asset.get("digest") or "").strip().lower()
    return d.split(":", 1)[1] if d.startswith("sha256:") else ""


def can_install(asset: dict) -> bool:
    """Whether this copy of FIT can install the update itself (else: Download only)."""
    if not settings.is_desktop or not asset or not _digest(asset):
        return False
    if not str(asset.get("url", "")).startswith(ALLOWED_PREFIX):
        return False
    ed = settings.edition
    if ed == "windows":
        return sys.platform == "win32" and getattr(sys, "frozen", False)
    if ed == "mac":
        app = _mac_app() if sys.platform == "darwin" else None
        return app is not None and os.access(app.parent, os.W_OK)      # can replace FIT.app there
    if ed == "linux":
        ai = os.environ.get("APPIMAGE")
        return bool(ai) and os.access(Path(ai).resolve().parent, os.W_OK)  # the new AppImage goes next to it
    if ed == "android":
        return ANDROID_INSTALL is not None
    return False


def _mac_app():
    p = Path(sys.executable).resolve()
    for parent in p.parents:
        if parent.suffix == ".app":
            return parent
    return None


def _download_dir() -> Path:
    if settings.edition == "android" and ANDROID_DIR:
        d = Path(ANDROID_DIR)
    elif settings.edition == "linux" and os.environ.get("APPIMAGE"):
        d = Path(os.environ["APPIMAGE"]).resolve().parent
    else:
        d = settings.data_dir / "updates"
    d.mkdir(parents=True, exist_ok=True)
    return d


def start() -> str:
    """Start installing the newest release in the background. Returns '' or why it can't."""
    from ..db import SessionLocal
    with SessionLocal() as db:
        info = updates.stored(db)
    latest = info.get("latest", "")
    if not latest or not updates.newer(latest):
        return "There is no newer version to install."
    asset = updates.pick_asset(info.get("assets", []))
    if not can_install(asset):
        return "This copy of FIT can't install the update itself – use Download instead."
    with _lock:
        if _state["status"] in ("backup", "downloading", "checking", "installing"):
            return ""
        _set(status="backup", message="Making a backup first…", done=0, total=asset.get("size", 0),
             version=latest)
    threading.Thread(target=_run, args=(asset, latest), name="fit-update", daemon=True).start()
    return ""


def _run(asset: dict, latest: str) -> None:
    try:
        from . import backup
        try:
            backup.run_backup(f"before updating to {latest}")
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(f"The backup before updating failed, so nothing was changed: {exc}") from None
        path = _download(asset)
        _set(status="installing", message=f"Installing FIT {latest} – FIT closes and opens again by itself…")
        log.info("Installing update %s from %s", latest, path)
        from ..audit import log_event
        from ..db import SessionLocal
        with SessionLocal() as db:
            log_event(db, "update", f"Installing FIT {latest} (from {__version__}): {path.name}")
            db.commit()
        INSTALLERS[settings.edition](path)
    except Exception as exc:  # noqa: BLE001
        log.exception("Update failed")
        _set(status="error", message=str(exc) or exc.__class__.__name__)


def _download(asset: dict) -> Path:
    url, name, want = asset["url"], Path(asset["name"]).name, _digest(asset)
    folder = _download_dir()
    target = folder / name
    part = folder / (name + ".part")
    _set(status="downloading", message=f"Downloading {name}…", done=0)
    req = urllib.request.Request(url, headers={"User-Agent": f"FIT/{__version__} ({settings.edition})"})
    kw = {"context": updates._ssl_context()} if url.startswith("https:") else {}
    h = hashlib.sha256()
    with urllib.request.urlopen(req, timeout=60, **kw) as r, open(part, "wb") as f:   # noqa: S310 (checked prefix)
        total = int(r.headers.get("Content-Length") or asset.get("size") or 0)
        _set(total=total)
        while True:
            chunk = r.read(1024 * 256)
            if not chunk:
                break
            f.write(chunk)
            h.update(chunk)
            _set(done=_state["done"] + len(chunk))
    _set(status="checking", message="Checking the download…")
    if h.hexdigest() != want:
        part.unlink(missing_ok=True)
        raise RuntimeError("The downloaded file doesn't match the one published on GitHub (SHA-256 check "
                           "failed), so it was deleted and nothing was installed. Try again later.")
    os.replace(part, target)
    return target


# ---- handing the file to the system ----------------------------------------------------------
def _quit_fit() -> None:
    from .. import desktop_gate
    if not desktop_gate.quit_now():
        threading.Timer(1.0, lambda: os._exit(0)).start()


def _install_windows(path: Path) -> None:
    # /FITSTART makes the installer start FIT again when it's done (see desktop/installer.iss)
    flags = 0x00000008 | 0x00000200          # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([str(path), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS", "/FITSTART"],
                     creationflags=flags, close_fds=True)
    time.sleep(1.5)
    _quit_fit()


def _helper(script: str) -> None:
    """Run a shell script that outlives FIT (it waits for FIT to close first)."""
    fd, sh = tempfile.mkstemp(prefix="fit-update-", suffix=".sh")
    with os.fdopen(fd, "w") as f:
        f.write("#!/bin/sh\n" + script + f'\nrm -f {shlex.quote(sh)}\n')
    os.chmod(sh, 0o700)
    subprocess.Popen(["/bin/sh", sh], start_new_session=True, close_fds=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)


def mac_script(dmg: Path, app: Path, pid: int) -> str:
    q = shlex.quote
    return f"""
while kill -0 {pid} 2>/dev/null; do sleep 0.5; done
MNT=$(mktemp -d /tmp/fit-update-mnt.XXXXXX)
hdiutil attach -nobrowse -noautoopen -readonly -mountpoint "$MNT" {q(str(dmg))} >/dev/null || exit 1
if ditto "$MNT/FIT.app" {q(str(app) + '.new')}; then
  rm -rf {q(str(app) + '.old')}; mv {q(str(app))} {q(str(app) + '.old')} && mv {q(str(app) + '.new')} {q(str(app))} \\
    && rm -rf {q(str(app) + '.old')}
fi
hdiutil detach "$MNT" >/dev/null 2>&1; rmdir "$MNT" 2>/dev/null
xattr -dr com.apple.quarantine {q(str(app))} 2>/dev/null
rm -f {q(str(dmg))}
open {q(str(app))}
"""


def linux_script(new: Path, old: Path, pid: int) -> str:
    q = shlex.quote
    rm_old = f"rm -f {q(str(old))}" if new.resolve() != old.resolve() else ":"
    return f"""
while kill -0 {pid} 2>/dev/null; do sleep 0.5; done
chmod 755 {q(str(new))}
{rm_old}
nohup {q(str(new))} >/dev/null 2>&1 &
"""


def _install_mac(path: Path) -> None:
    _helper(mac_script(path, _mac_app(), os.getpid()))
    _quit_fit()


def _install_linux(path: Path) -> None:
    os.chmod(path, 0o755)
    _helper(linux_script(path, Path(os.environ["APPIMAGE"]), os.getpid()))
    _quit_fit()


def _install_android(path: Path) -> None:
    if not ANDROID_INSTALL(str(path)):
        raise RuntimeError("Android's install screen didn't open. Open the downloaded file from Downloads instead.")
    _set(status="done", message="Android's install screen is open – tap Update. FIT closes while it updates; "
                                "open it again from its icon.")


INSTALLERS = {"windows": _install_windows, "mac": _install_mac, "linux": _install_linux, "android": _install_android}


def machine() -> str:
    return platform.machine()

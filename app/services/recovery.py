"""Password recovery by email (Docker from FIT 2.3; Windows and Mac apps from 2.5).

"Forgot password?" on the sign-in page: FIT emails a one-time recovery code to the recovery
address (Admin → Password recovery), using the mail server set up for backup alerts.
- only while sign-in is on (with sign-in off there's no password to forget, and Admin hides it)
- the code is 8 characters (XXXX-XXXX), valid for 15 minutes, works once; only a keyed hash
  of it is stored
- at most 3 codes per account per hour; 5 wrong tries cancel a code; on Docker wrong codes also count
  toward the sign-in lockout for that username and IP address
- the reply is the same whether or not the username exists
- after a reset: every signed-in session is signed out (see auth.session_version), and FIT emails
  "your password was changed"
"""
import hashlib
import hmac
import json
import logging
import secrets
import threading
import time
from datetime import datetime

from ..config import settings

log = logging.getLogger("fit")

KEY = "pw_recovery"
CODE_MINUTES = 15
MAX_PER_HOUR = 3
MAX_TRIES = 5
ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"      # no 0/O, 1/I/L


def _meta(db, key):
    from ..models import AppMeta
    m = db.get(AppMeta, key)
    try:
        return json.loads(m.value) if m and m.value else {}
    except ValueError:
        return {}


def _set(db, key, value):
    from ..models import AppMeta
    m = db.get(AppMeta, key)
    text = json.dumps(value)
    if m:
        m.value = text
    else:
        db.add(AppMeta(key=key, value=text))


def _drop(db, key):
    from ..models import AppMeta
    m = db.get(AppMeta, key)
    if m:
        db.delete(m)


def load(db) -> dict:
    from . import alerts
    cfg = {"enabled": False, "email": "", **_meta(db, KEY)}
    if not cfg["email"]:
        cfg["email"] = alerts.load(db).get("email_to", "")
    return cfg


def save(db, enabled: bool, email: str) -> None:
    _set(db, KEY, {"enabled": bool(enabled), "email": (email or "").strip()[:300]})


def mail_ready(db) -> bool:
    from . import alerts
    a = alerts.load(db)
    return bool(a.get("smtp_host"))


def signin_on(db) -> bool:
    from .. import prefs as prefs_mod
    p = prefs_mod.load(db)
    return not (p.login_off and p.setup_done)


def active(db) -> bool:
    """Usable when turned on, with an address and a mail server, and only while sign-in is on."""
    if not signin_on(db):
        return False
    cfg = load(db)
    return bool(cfg["enabled"] and cfg["email"] and mail_ready(db))


def _hash(code: str) -> str:
    norm = code.strip().upper().replace("-", "").replace(" ", "")
    return hmac.new(settings.session_secret.encode(), norm.encode(), hashlib.sha256).hexdigest()


def _new_code() -> str:
    c = "".join(secrets.choice(ALPHABET) for _ in range(8))
    return f"{c[:4]}-{c[4:]}"


def _send(db, subject: str, body: str) -> None:
    """Email the recovery address in the background (the page answers at once either way)."""
    from . import alerts
    cfg = {**alerts.load(db), "email_to": load(db)["email"]}

    def run():
        try:
            alerts._email(cfg, subject, body)
            log.info("Recovery email sent: %s", subject)
        except Exception as exc:  # noqa: BLE001
            log.warning("Recovery email failed: %s", exc)
    threading.Thread(target=run, name="fit-recovery-mail", daemon=True).start()


def request_code(db, username: str, ip: str) -> None:
    """Send a code if the account exists and the hourly limit allows. Caller commits."""
    from sqlalchemy import select
    from ..audit import log_event
    from ..models import User
    user = db.scalars(select(User).where(User.username == username.strip())).first()
    if not user or not active(db):
        log_event(db, "reset-request", f"Recovery code asked for unknown '{username.strip()[:100]}' from {ip}"
                  if not user else f"Recovery code asked for '{user.username}' from {ip} – recovery is off")
        return
    k = f"pwreset:{user.id}"
    rec = _meta(db, k)
    now = time.time()
    sent = [t for t in rec.get("sent", []) if now - t < 3600]
    if len(sent) >= MAX_PER_HOUR:
        log_event(db, "reset-request", f"Recovery code for '{user.username}' from {ip} not sent – "
                                       f"{MAX_PER_HOUR} already sent this hour")
        return
    code = _new_code()
    sent.append(now)
    _set(db, k, {"hash": _hash(code), "expires": now + CODE_MINUTES * 60, "tries": 0, "sent": sent})
    log_event(db, "reset-request", f"Recovery code sent for '{user.username}' (asked from {ip})")
    _send(db, "FIT password recovery code",
          f"Someone asked to reset the password for the FIT account '{user.username}'.\n\n"
          f"Recovery code:  {code}\n\n"
          f"It works once, for {CODE_MINUTES} minutes. Enter it on FIT's password reset page "
          f"together with a new password.\n\nRequested {_where(ip)} at "
          f"{datetime.now():%Y-%m-%d %H:%M}. If this wasn't you, ignore this email – your password "
          f"stays as it is – and check Admin → Failed sign-ins.")


def _where(ip: str) -> str:
    if settings.is_desktop:
        return "in the FIT app on " + {"mac": "the Mac", "linux": "the Linux computer", "android": "the tablet"}.get(settings.edition, "the PC")
    return f"from IP address {ip}"


def check_code(db, username: str, code: str):
    """The User if `code` is the valid, unexpired code for that account (used up), else None."""
    from sqlalchemy import select
    from ..models import User
    user = db.scalars(select(User).where(User.username == username.strip())).first()
    if not user:
        return None
    k = f"pwreset:{user.id}"
    rec = _meta(db, k)
    if not rec.get("hash") or time.time() > rec.get("expires", 0):
        return None
    if not hmac.compare_digest(rec["hash"], _hash(code)):
        rec["tries"] = rec.get("tries", 0) + 1
        if rec["tries"] >= MAX_TRIES:
            rec.pop("hash", None)          # too many wrong tries: the code is cancelled
        _set(db, k, rec)
        return None
    rec.pop("hash", None)
    rec.pop("expires", None)
    _set(db, k, rec)                       # used: keeps only the hourly count
    return user


def password_changed(db, username: str, how: str, ip: str = "") -> None:
    """Email the recovery address that the password changed (if recovery is on)."""
    if not active(db):
        return
    _send(db, "Your FIT password was changed",
          f"The password for the FIT account '{username}' was changed {how} at "
          f"{datetime.now():%Y-%m-%d %H:%M}" + (f" {_where(ip)}" if ip else "") + ".\n\n"
          + ("If this wasn't you, reset the password now with Forgot password? on FIT's sign-in "
             "page and check Admin → Failed sign-ins." if settings.is_desktop else
             "Every other signed-in session was signed out. If this wasn't you, reset the password "
             "now (Forgot password? on the sign-in page, or `./entrypoint.sh set-password` on the "
             "server) and check Admin → Failed sign-ins."))

"""Backup alerts (FIT 2.2): tell someone when a backup fails, when none has worked for too long,
and when backups work again.

Channels (set in Admin → Backup alerts; either or both):
- a webhook: Home Assistant (JSON), ntfy (text with a title), or any URL that takes JSON
- email over SMTP (the password is stored encrypted with FIT's key)
Alerts are sent in the background, so a slow or unreachable server never holds up FIT.
"""
import json
import logging
import smtplib
import socket
import ssl
import threading
import urllib.request
from datetime import datetime, timedelta
from email.message import EmailMessage

from .. import __version__
from ..config import settings

log = logging.getLogger("fit")

KEY, STATE_KEY = "alerts", "alerts_state"
WEBHOOK_TYPES = {"home_assistant": "Home Assistant", "ntfy": "ntfy", "json": "Other (JSON)"}
SECURITY = {"starttls": "STARTTLS (port 587)", "ssl": "SSL/TLS (port 465)", "none": "None"}
# Overdue alert: hours *late* compared with the backup schedule (0 = off). 2.2 stored the total
# hours for a daily schedule (26/50/74/170); those are read as 2/24/48/168 late.
OVERDUE_CHOICES = (0, 2, 24, 48, 72, 168)
_OLD_OVERDUE = {26: 2, 50: 24, 74: 48, 170: 168}
REPEAT_HOURS = 12                                # same failure: at most one alert per 12 hours


def defaults() -> dict:
    return {"webhook_url": "", "webhook_type": "home_assistant",
            "email_to": "", "email_from": "", "smtp_host": "", "smtp_port": 587,
            "smtp_security": "starttls", "smtp_user": "", "smtp_password": "",
            "overdue_hours": 0 if settings.is_desktop else 2, "on_recovery": True}


def _meta_get(db, key):
    from ..models import AppMeta
    m = db.get(AppMeta, key)
    try:
        return json.loads(m.value) if m and m.value else {}
    except ValueError:
        return {}


def _meta_set(db, key, value: dict):
    from ..models import AppMeta
    m = db.get(AppMeta, key)
    text = json.dumps(value)
    if m:
        m.value = text
    else:
        db.add(AppMeta(key=key, value=text))


def load(db) -> dict:
    """Settings, with the SMTP password decrypted (never shown on the page)."""
    cfg = {**defaults(), **_meta_get(db, KEY)}
    cfg["overdue_hours"] = _OLD_OVERDUE.get(cfg.get("overdue_hours"), cfg.get("overdue_hours") or 0)
    if cfg.get("smtp_password"):
        from .. import crypto
        try:
            cfg["smtp_password"] = crypto.decrypt(cfg["smtp_password"])
        except Exception:  # noqa: BLE001
            cfg["smtp_password"] = ""
    return cfg


def save(db, cfg: dict) -> None:
    from .. import crypto
    out = {k: cfg.get(k, v) for k, v in defaults().items()}
    out["smtp_password"] = crypto.encrypt(out["smtp_password"]) if out["smtp_password"] else ""
    _meta_set(db, KEY, out)


def channels(cfg: dict) -> list[str]:
    out = []
    if cfg.get("webhook_url"):
        out.append(WEBHOOK_TYPES.get(cfg.get("webhook_type"), "Webhook"))
    if cfg.get("email_to") and cfg.get("smtp_host"):
        out.append("Email")
    return out


# ---- sending ---------------------------------------------------------------------
def _webhook(cfg: dict, event: str, title: str, message: str) -> str:
    url, kind = cfg["webhook_url"], cfg.get("webhook_type", "json")
    headers = {"User-Agent": f"FIT/{__version__}"}
    if kind == "ntfy":
        body = message.encode("utf-8")
        headers.update({"Title": title.encode("ascii", "replace").decode(),
                        "Priority": "high" if event in ("failed", "overdue") else "default",
                        "Tags": "warning" if event in ("failed", "overdue") else "white_check_mark",
                        "Content-Type": "text/plain; charset=utf-8"})
    else:
        body = json.dumps({"app": "FIT", "event": event, "title": title, "message": message,
                           "time": datetime.now().isoformat(timespec="seconds"),
                           "version": __version__, "edition": settings.edition}).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=10) as r:      # noqa: S310 (URL set by the admin)
        return f"HTTP {r.status}"


def _email(cfg: dict, title: str, message: str) -> str:
    msg = EmailMessage()
    msg["Subject"] = title
    msg["From"] = cfg.get("email_from") or cfg.get("smtp_user") or cfg["email_to"]
    msg["To"] = cfg["email_to"]
    msg.set_content(message + "\n\n— FIT – Firearms Inventory Tracker " + __version__)
    host, port, sec = cfg["smtp_host"], int(cfg.get("smtp_port") or 0), cfg.get("smtp_security")
    ctx = ssl.create_default_context()
    # The name FIT gives the mail server (EHLO): this computer's own name. smtplib's default looks it up
    # in DNS (socket.getfqdn), which can take half a minute on some networks and Macs.
    me = (socket.gethostname() or "localhost").split(".")[0] or "localhost"
    if sec == "ssl":
        s = smtplib.SMTP_SSL(host, port or 465, timeout=15, context=ctx, local_hostname=me)
    else:
        s = smtplib.SMTP(host, port or 587, timeout=15, local_hostname=me)
    with s:
        if sec == "starttls":
            s.starttls(context=ctx)
        if cfg.get("smtp_user"):
            s.login(cfg["smtp_user"], cfg.get("smtp_password", ""))
        s.send_message(msg)
    return "sent"


def send(cfg: dict, event: str, title: str, message: str) -> list[tuple[str, bool, str]]:
    """Send now on every channel that is set up. Returns (channel, ok, detail) for each."""
    results = []
    if cfg.get("webhook_url"):
        try:
            results.append(("Webhook", True, _webhook(cfg, event, title, message)))
        except Exception as exc:  # noqa: BLE001
            results.append(("Webhook", False, str(exc)[:200]))
    if cfg.get("email_to") and cfg.get("smtp_host"):
        try:
            results.append(("Email", True, _email(cfg, title, message)))
        except Exception as exc:  # noqa: BLE001
            results.append(("Email", False, str(exc)[:200]))
    for ch, ok, detail in results:
        (log.info if ok else log.warning)("Backup alert (%s) via %s: %s", event, ch, detail)
    return results


def _mark_sent(st: dict, event: str) -> None:
    st["last_sent"] = {**st.get("last_sent", {}), event: datetime.now().isoformat(timespec="seconds")}


def _record(event: str, results) -> None:
    """Remember how the last alert went (shown on the Admin page)."""
    from ..db import SessionLocal
    with SessionLocal() as db:
        st = _meta_get(db, STATE_KEY)
        st["last_result"] = {"event": event, "time": datetime.now().isoformat(timespec="minutes"),
                             "results": [[c, ok, d] for c, ok, d in results]}
        _meta_set(db, STATE_KEY, st)
        db.commit()


def _send_later(event: str, title: str, message: str) -> None:
    from ..db import SessionLocal
    with SessionLocal() as db:
        cfg = load(db)
    if not channels(cfg):
        return

    def run():
        try:
            _record(event, send(cfg, event, title, message))
        except Exception:  # noqa: BLE001
            log.exception("Sending a backup alert failed")
    threading.Thread(target=run, name="fit-alert", daemon=True).start()


def state(db) -> dict:
    return _meta_get(db, STATE_KEY)


def _recent(st: dict, event: str, hours: float) -> bool:
    t = (st.get("last_sent") or {}).get(event)
    try:
        return bool(t) and datetime.now() - datetime.fromisoformat(t) < timedelta(hours=hours)
    except ValueError:
        return False


# ---- events from the backup code --------------------------------------------------------
def backup_failed(error: str) -> None:
    from ..db import SessionLocal
    with SessionLocal() as db:
        st = _meta_get(db, STATE_KEY)
        repeat = st.get("failing") and _recent(st, "failed", REPEAT_HOURS)
        st["failing"] = True
        if not repeat:
            _mark_sent(st, "failed")
        _meta_set(db, STATE_KEY, st)
        db.commit()
    if not repeat:
        _send_later("failed", "FIT backup failed",
                    f"The FIT backup at {datetime.now():%Y-%m-%d %H:%M} failed:\n{error}\n\n"
                    "Your data in FIT is fine; only the backup didn't work. See Admin → Backups.")


def backup_ok(name: str) -> None:
    from ..db import SessionLocal
    with SessionLocal() as db:
        st = _meta_get(db, STATE_KEY)
        was = st.get("failing") or st.get("overdue")
        st["failing"] = st["overdue"] = False
        if was:
            _mark_sent(st, "recovered")
        _meta_set(db, STATE_KEY, st)
        db.commit()
        on_recovery = load(db).get("on_recovery", True)
    if was and on_recovery:
        _send_later("recovered", "FIT backups are working again",
                    f"The FIT backup worked again at {datetime.now():%Y-%m-%d %H:%M}: {name}")


def check_overdue(db, last_backup: str | None, expected_hours: int = 24) -> None:
    """Called by the backup scheduler about once a minute. `expected_hours`: the time between
    scheduled backups (24 for daily, 168 for weekly …); the alert comes when the last successful
    backup is older than that plus the chosen lateness."""
    late = int(load(db).get("overdue_hours") or 0)
    if not late or not settings.backups_enabled:
        return
    hours = expected_hours + late
    try:
        last = datetime.fromisoformat(last_backup) if last_backup else None
    except ValueError:
        last = None
    if last and datetime.now() - last < timedelta(hours=hours):
        return
    st = _meta_get(db, STATE_KEY)
    if _recent(st, "overdue", 24):
        return
    st["overdue"] = True
    _mark_sent(st, "overdue")
    _meta_set(db, STATE_KEY, st)
    db.commit()
    when = f"since {last:%Y-%m-%d %H:%M}" if last else "yet"
    _send_later("overdue", "No FIT backup for too long",
                f"FIT hasn't made a successful backup {when} – a scheduled backup is overdue. "
                "Check Admin → Backups.")

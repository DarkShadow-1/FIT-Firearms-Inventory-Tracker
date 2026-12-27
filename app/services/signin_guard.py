"""Sign-in lockout (Docker, FIT 2.2).

Failed sign-ins are counted per username and per IP address, each with its own settings
(Admin → Sign-in protection):
- on / off
- free attempts: how many wrong passwords before any waiting
- wait: how long sign-in is refused after the first failure past the free attempts
- growth: how the wait grows with each further failure – multiplied by a factor (×2 doubles it)
  or with seconds added (+30 s)
- maximum wait
- forget after: failures are forgotten after this many hours without another one
A correct sign-in clears the counts for that username and that IP address. While a username or
address is locked, FIT doesn't check the password at all.
"""
import json
import time

from sqlalchemy import delete, select

from ..config import settings

KEY = "signin_lockout"
KEEP_DAYS = 90            # failed sign-ins: the log and their audit-log lines are kept this long
OUTCOMES = {"wrong": "Wrong username or password", "locked": "Wrong – sign-in locked",
            "refused": "Refused – locked", "code": "Wrong or expired recovery code"}
KINDS = {"user": "Username", "ip": "IP address"}


def defaults() -> dict:
    return {
        "user": {"enabled": True, "free": 5, "delay": 30, "mode": "multiply", "growth": 2.0,
                 "max": 900, "forget_hours": 24},
        "ip": {"enabled": True, "free": 10, "delay": 30, "mode": "multiply", "growth": 2.0,
               "max": 900, "forget_hours": 24},
    }


LIMITS = {"free": (0, 100), "delay": (1, 86400), "growth": (0, 100), "max": (1, 7 * 86400),
          "forget_hours": (1, 24 * 30)}


def active() -> bool:
    """Only the Docker version: on the desktop apps every sign-in comes from this computer."""
    return not settings.is_desktop


def load(db) -> dict:
    from ..models import AppMeta
    out = defaults()
    m = db.get(AppMeta, KEY)
    try:
        saved = json.loads(m.value) if m and m.value else {}
    except ValueError:
        saved = {}
    for kind in KINDS:
        out[kind].update({k: v for k, v in (saved.get(kind) or {}).items() if k in out[kind]})
    return out


def clean(raw: dict) -> dict:
    """Settings from the form, checked and limited to sensible values."""
    out = defaults()
    for kind in KINDS:
        r = raw.get(kind) or {}
        c = out[kind]
        c["enabled"] = bool(r.get("enabled"))
        c["mode"] = "add" if r.get("mode") == "add" else "multiply"
        for k, (lo, hi) in LIMITS.items():
            try:
                v = float(r.get(k, c[k]))
            except (TypeError, ValueError):
                v = c[k]
            v = min(max(v, lo), hi)
            c[k] = v if k == "growth" else int(v)
        if c["mode"] == "multiply" and c["growth"] < 1:
            c["growth"] = 1.0
        c["max"] = max(c["max"], c["delay"])
    return out


def save(db, cfg: dict) -> None:
    from ..models import AppMeta
    m = db.get(AppMeta, KEY)
    text = json.dumps(cfg)
    if m:
        m.value = text
    else:
        db.add(AppMeta(key=KEY, value=text))


def wait_for(c: dict, failures: int) -> int:
    """Seconds sign-in is refused after `failures` failed attempts in a row."""
    k = failures - int(c["free"])
    if k <= 0:
        return 0
    if c["mode"] == "add":
        w = c["delay"] + c["growth"] * (k - 1)
    else:
        w = c["delay"] * (c["growth"] ** min(k - 1, 60))
    return int(min(w, c["max"]))


def schedule(c: dict, n: int = 8) -> list[int]:
    """The waits after the first n failures past the free ones (shown on the Admin page)."""
    return [wait_for(c, int(c["free"]) + i) for i in range(1, n + 1)]


def _keys(username: str, ip: str) -> dict:
    return {"user": (username or "").strip().lower()[:200], "ip": (ip or "unknown")[:200]}


def blocked(db, username: str, ip: str) -> tuple[int, str]:
    """(seconds still to wait, "user"/"ip") – (0, "") when sign-in may be tried."""
    if not active():
        return 0, ""
    from ..models import SigninFailure
    cfg, now = load(db), time.time()
    worst = (0, "")
    for kind, key in _keys(username, ip).items():
        if not cfg[kind]["enabled"]:
            continue
        row = db.get(SigninFailure, (kind, key))
        if row and row.blocked_until > now:
            worst = max(worst, (int(row.blocked_until - now) + 1, kind))
    return worst


def record_failure(db, username: str, ip: str) -> int:
    """Count a failed sign-in; returns the seconds sign-in is now refused (0 = not locked).
    Caller commits."""
    if not active():
        return 0
    from ..models import SigninFailure
    purge(db)
    cfg, now, longest = load(db), time.time(), 0
    db.flush()
    for kind, key in _keys(username, ip).items():
        c = cfg[kind]
        if not c["enabled"]:
            continue
        row = db.get(SigninFailure, (kind, key))
        if row is None:
            row = SigninFailure(kind=kind, key=key, failures=0, last_failed=0, blocked_until=0)
            db.add(row)
        if now - (row.last_failed or 0) > c["forget_hours"] * 3600:
            row.failures = 0
        row.failures = (row.failures or 0) + 1
        row.last_failed = now
        w = wait_for(c, row.failures)
        row.blocked_until = now + w if w else 0
        longest = max(longest, w)
    return longest


def record_success(db, username: str, ip: str) -> None:
    from ..models import SigninFailure
    for kind, key in _keys(username, ip).items():
        db.execute(delete(SigninFailure).where(SigninFailure.kind == kind, SigninFailure.key == key))


def purge(db) -> None:
    """Delete counts that are past their "forget failures after" time. Caller commits."""
    from ..models import SigninFailure
    cfg, now = load(db), time.time()
    for kind in KINDS:
        cutoff = now - cfg[kind]["forget_hours"] * 3600
        db.execute(delete(SigninFailure).where(SigninFailure.kind == kind,
                                               SigninFailure.last_failed < cutoff,
                                               SigninFailure.blocked_until < now))


def current(db) -> list[dict]:
    """Usernames and addresses with recent failures, for the Admin page."""
    from ..models import SigninFailure
    purge(db)
    db.commit()
    cfg, now, out = load(db), time.time(), []
    for row in db.scalars(select(SigninFailure).order_by(SigninFailure.last_failed.desc())):
        if now - row.last_failed > cfg.get(row.kind, cfg["user"])["forget_hours"] * 3600:
            continue
        out.append({"kind": row.kind, "label": KINDS.get(row.kind, row.kind), "key": row.key,
                    "failures": row.failures, "last": time.strftime("%Y-%m-%d %H:%M", time.localtime(row.last_failed)),
                    "locked": int(row.blocked_until - now) + 1 if row.blocked_until > now else 0})
    return out


def clear(db, kind: str | None = None, key: str | None = None) -> None:
    from ..models import SigninFailure
    q = delete(SigninFailure)
    if kind and key is not None:
        q = q.where(SigninFailure.kind == kind, SigninFailure.key == key)
    db.execute(q)


def human(seconds: int) -> str:
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds} s"
    m, s = divmod(seconds, 60)
    if m < 60:
        return f"{m} min" + (f" {s} s" if s and m < 10 else "")
    h, m = divmod(m, 60)
    return f"{h} h" + (f" {m} min" if m else "")


# ---- the log of failed sign-ins (Admin → Failed sign-ins) -----------------------------------
def log_attempt(db, username: str, ip: str, outcome: str) -> None:
    """Record one failed or refused sign-in (all editions). Caller commits."""
    from ..models import SigninAttempt
    purge_log(db)
    db.add(SigninAttempt(username=(username or "").strip()[:200], ip=(ip or "unknown")[:200],
                         outcome=outcome))


def purge_log(db) -> int:
    """Delete failed-sign-in entries older than KEEP_DAYS – in this log and in the audit log."""
    from datetime import datetime, timedelta, timezone
    from ..models import AuditLog, SigninAttempt
    cutoff = datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS)
    n = db.execute(delete(SigninAttempt).where(SigninAttempt.at < cutoff)).rowcount or 0
    n += db.execute(delete(AuditLog).where(AuditLog.action.in_(("login-failed", "login-blocked")),
                                           AuditLog.timestamp < cutoff)).rowcount or 0
    return n

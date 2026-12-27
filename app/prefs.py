"""App settings changed on the Admin page (kept in the database, in app_meta).

They belong to this copy of FIT: Reset, Restore and Transfer don't change them.
"""
from dataclasses import dataclass

from sqlalchemy import select

from .config import settings

KEYS = ("login_required", "idle_minutes", "dash_hide_costs", "dash_hide_sold", "setup_done",
        "dash_hide_ammo", "dash_hide_recent", "backup_every", "backup_days", "backup_keep",
        "session_hours", "session_epoch")
SESSION_CHOICES = (1, 2, 4, 8, 12, 24, 72, 168)     # hours a sign-in lasts at most (2.4)
# How often automatic backups run (Admin → Backups). "days" = every backup_days days.
BACKUP_EVERY = {"daily": "Daily", "weekly": "Weekly", "biweekly": "Every 2 weeks (bi-weekly)",
                "monthly": "Monthly", "days": "Every … days"}
KEEP_MAX = 365
IDLE_CHOICES = (0, 5, 10, 15, 30, 60, 120, 240, 480)   # minutes; 0 = never sign out


@dataclass
class Prefs:
    login_required: bool = True
    idle_minutes: int = 30          # 0 = off
    dash_hide_costs: bool = False
    dash_hide_sold: bool = False
    setup_done: bool = False
    dash_hide_ammo: bool = False
    dash_hide_recent: bool = False
    backup_every: str = "daily"
    backup_days: int = 3           # used when backup_every == "days"
    backup_keep: int = 0           # 0 = the default (FIT_BACKUP_KEEP, 30)
    session_hours: int = 12        # a sign-in ends after this long, active or not
    session_epoch: int = 0         # "Sign out everywhere" adds 1: older sessions stop working

    @property
    def login_off(self) -> bool:
        return not self.login_required


def load(db=None) -> Prefs:
    from .db import SessionLocal
    from .models import AppMeta
    p = Prefs(idle_minutes=settings.idle_minutes)
    try:
        if db is None:
            with SessionLocal() as s:
                rows = dict(s.execute(select(AppMeta.key, AppMeta.value).where(AppMeta.key.in_(KEYS))).all())
        else:
            rows = dict(db.execute(select(AppMeta.key, AppMeta.value).where(AppMeta.key.in_(KEYS))).all())
    except Exception:  # noqa: BLE001 – before the database exists
        return p
    if "login_required" in rows:
        p.login_required = rows["login_required"] != "0"
    if (rows.get("idle_minutes") or "").isdigit():
        p.idle_minutes = int(rows["idle_minutes"])
    p.dash_hide_costs = rows.get("dash_hide_costs") == "1"
    p.dash_hide_sold = rows.get("dash_hide_sold") == "1"
    p.setup_done = rows.get("setup_done") == "1"
    p.dash_hide_ammo = rows.get("dash_hide_ammo") == "1"
    p.dash_hide_recent = rows.get("dash_hide_recent") == "1"
    if rows.get("backup_every") in BACKUP_EVERY:
        p.backup_every = rows["backup_every"]
    if (rows.get("backup_days") or "").isdigit():
        p.backup_days = max(1, min(365, int(rows["backup_days"])))
    if (rows.get("session_hours") or "").isdigit() and int(rows["session_hours"]) in SESSION_CHOICES:
        p.session_hours = int(rows["session_hours"])
    if (rows.get("session_epoch") or "").isdigit():
        p.session_epoch = int(rows["session_epoch"])
    if (rows.get("backup_keep") or "").isdigit():
        p.backup_keep = max(0, min(KEEP_MAX, int(rows["backup_keep"])))
    return p


def backup_keep(p: "Prefs | None" = None) -> int:
    """How many backups to keep: the Admin setting, or FIT_BACKUP_KEEP (default 30)."""
    p = p or load()
    return p.backup_keep or settings.backup_keep


def backup_label(p: Prefs) -> str:
    if p.backup_every == "days":
        return "Every day" if p.backup_days == 1 else f"Every {p.backup_days} days"
    return BACKUP_EVERY[p.backup_every]


def save(db, **values) -> None:
    """save(db, login_required=False, idle_minutes=0, ...) – caller commits."""
    from .models import AppMeta
    for key, v in values.items():
        assert key in KEYS, key
        text = ("1" if v else "0") if isinstance(v, bool) else str(v)
        m = db.get(AppMeta, key)
        if m:
            m.value = text
        else:
            db.add(AppMeta(key=key, value=text))


def hours_label(h: int) -> str:
    if h < 24:
        return f"{h} hour{'s' if h != 1 else ''}"
    d = h // 24
    return "1 week" if d == 7 else f"{d} day{'s' if d != 1 else ''}"


def idle_label(minutes: int) -> str:
    if not minutes:
        return "Never"
    if minutes < 60:
        return f"{minutes} minutes"
    h = minutes // 60
    return f"{h} hour{'s' if h != 1 else ''}"

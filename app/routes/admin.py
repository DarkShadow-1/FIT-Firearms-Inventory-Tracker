import json
import os
import secrets
from pathlib import Path

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import APP_NAME, __version__
from ..audit import log_event
from ..db import get_db
from .. import prefs as prefs_mod
from ..models import Accessory, Ammo, AuditLog, Firearm, Photo, User
from ..config import settings
from ..services import alerts, backup, recovery, signin_guard, transfer, updates
from ..web import flash, redirect, render

router = APIRouter(prefix="/admin")


def _count(db: Session, model) -> int:
    return db.scalar(select(func.count()).select_from(model)) or 0


def _moved_from_postgres() -> dict:
    """FIT 3.x Docker wrote this file when it moved a FIT 2.x PostgreSQL database (shown on Admin)."""
    import json
    try:
        return json.loads((settings.data_dir / "fit-migrated-from-postgresql.json").read_text())
    except (OSError, ValueError):
        return {}


@router.get("")
def about(request: Request, db: Session = Depends(get_db)):
    return render(request, "admin/about.html", {
        "app_name": APP_NAME, "version": __version__,
        "desktop": settings.is_desktop, "edition": settings.edition,
        "schema": backup.schema_version(db), "backup": backup.status(db),
        "db_encryption": __import__("app.db", fromlist=["x"]).database_encryption(),
        "fit_backups": True, "moved": _moved_from_postgres(),
        "updates": updates.status(db),
        "root_fallback": os.environ.get("FIT_ROOT_FALLBACK", ""),
        "run_as": ("" if settings.is_desktop else
                   ("root" if os.geteuid() == 0 else f"user fit (uid {os.geteuid()})") if hasattr(os, "geteuid") else ""),
        "keyreport": __import__("app.services.keycheck", fromlist=["report"]).report(db),
        "dups": __import__("app.services.serials", fromlist=["x"]).duplicate_groups(db),
        "backups": backup.list_backups()[:10],
        "backup_check": backup.last_check(db), "file_checks": backup.file_checks(db),
        "idle_choices": [(m, prefs_mod.idle_label(m)) for m in prefs_mod.IDLE_CHOICES],
        "backup_every": prefs_mod.BACKUP_EVERY,
        "session_choices": [(h, prefs_mod.hours_label(h)) for h in prefs_mod.SESSION_CHOICES],
        "has_user": _count(db, User) > 0,
        "first_user": (db.scalars(select(User.username).order_by(User.id)).first() or ""),
        "counts": {"Firearms": _count(db, Firearm), "Photos": _count(db, Photo),
                   "Ammo entries": _count(db, Ammo), "Accessories": _count(db, Accessory)},
        **_alerts_ctx(db), **_lockout_ctx(db)})


def _alerts_ctx(db) -> dict:
    cfg = alerts.load(db)
    st = alerts.state(db)
    return {"alerts": {**cfg, "has_password": bool(cfg.get("smtp_password")), "smtp_password": ""},
            "alert_channels": alerts.channels(cfg), "alert_last": st.get("last_result"),
            "webhook_types": alerts.WEBHOOK_TYPES, "smtp_security": alerts.SECURITY,
            "overdue_choices": [(h, {0: "Off", 2: "as soon as one is missed (2 hours late)",
                                     24: "1 day late", 48: "2 days late", 72: "3 days late",
                                     168: "1 week late"}[h]) for h in alerts.OVERDUE_CHOICES]}


def _lockout_ctx(db) -> dict:
    # Password recovery: every edition, shown only while sign-in is on (see the template).
    rec = {"recovery": recovery.load(db), "recovery_mail_ready": recovery.mail_ready(db),
           "recovery_active": recovery.active(db), "recovery_shown": recovery.signin_on(db)}
    if not signin_guard.active():
        return {"lockout": None, **rec}
    cfg = signin_guard.load(db)
    return {**rec, "lockout": cfg, "lockout_kinds": signin_guard.KINDS,
            "lockout_schedule": {k: [signin_guard.human(w) for w in signin_guard.schedule(cfg[k], 6)]
                                 for k in signin_guard.KINDS},
            "lockout_current": signin_guard.current(db), "human": signin_guard.human}


def _alerts_from_form(form, current: dict) -> dict:
    cfg = dict(current)
    for k in ("webhook_url", "email_to", "email_from", "smtp_host", "smtp_user"):
        cfg[k] = (form.get(k) or "").strip()[:500]
    if cfg["webhook_url"] and not cfg["webhook_url"].lower().startswith(("http://", "https://")):
        raise ValueError("The webhook address must start with http:// or https://")
    cfg["webhook_type"] = form.get("webhook_type") if form.get("webhook_type") in alerts.WEBHOOK_TYPES else "json"
    cfg["smtp_security"] = form.get("smtp_security") if form.get("smtp_security") in alerts.SECURITY else "starttls"
    try:
        cfg["smtp_port"] = max(1, min(65535, int(form.get("smtp_port") or 0))) if form.get("smtp_port") else \
            (465 if cfg["smtp_security"] == "ssl" else 587)
    except ValueError:
        raise ValueError("The SMTP port must be a number") from None
    if form.get("smtp_password"):
        cfg["smtp_password"] = form.get("smtp_password")
    elif form.get("clear_password") == "on":
        cfg["smtp_password"] = ""
    try:
        h = int(form.get("overdue_hours") or 0)
    except ValueError:
        h = 0
    cfg["overdue_hours"] = h if h in alerts.OVERDUE_CHOICES else 0
    cfg["on_recovery"] = form.get("on_recovery") == "on"
    return cfg


@router.post("/settings/alerts")
async def settings_alerts(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    try:
        cfg = _alerts_from_form(form, alerts.load(db))
    except ValueError as exc:
        flash(request, str(exc), "error")
        return redirect("/admin#alerts")
    alerts.save(db, cfg)
    ch = alerts.channels(cfg)
    log_event(db, "settings", "Backup alerts: " + (", ".join(ch) if ch else "off"))
    db.commit()
    if form.get("action") == "test":
        if not ch:
            flash(request, "Saved. Set up a webhook or email first, then send a test.", "error")
            return redirect("/admin#alerts")
        results = alerts.send(cfg, "test", "FIT test alert",
                              "This is a test of FIT's backup alerts. If you can read this, alerts work.")
        alerts._record("test", results)
        for chn, ok, detail in results:
            flash(request, f"Test alert via {chn}: {'sent' if ok else 'FAILED'} ({detail})", "ok" if ok else "error")
        return redirect("/admin#alerts")
    flash(request, "Backup alerts: " + (f"on ({', '.join(ch)})." if ch else "off (no webhook or email set)."))
    return redirect("/admin#alerts")


@router.post("/settings/lockout")
async def settings_lockout(request: Request, db: Session = Depends(get_db)):
    if not signin_guard.active():
        return redirect("/admin")
    form = await request.form()
    raw = {kind: {"enabled": form.get(f"{kind}_enabled") == "on", "mode": form.get(f"{kind}_mode"),
                  "free": form.get(f"{kind}_free"), "delay": form.get(f"{kind}_delay"),
                  "growth": form.get(f"{kind}_growth"),
                  "max": int(float(form.get(f"{kind}_max") or 15) * 60),
                  "forget_hours": form.get(f"{kind}_forget_hours")}
           for kind in signin_guard.KINDS}
    cfg = signin_guard.clean(raw)
    signin_guard.save(db, cfg)
    summary = "; ".join(
        f"{signin_guard.KINDS[k]}: " + ("off" if not c["enabled"] else
            f"{c['free']} free, wait {signin_guard.human(c['delay'])} "
            f"{'×' + format(c['growth'], 'g') if c['mode'] == 'multiply' else '+' + signin_guard.human(c['growth'])}"
            f", max {signin_guard.human(c['max'])}")
        for k, c in cfg.items())
    log_event(db, "settings", "Sign-in protection – " + summary)
    db.commit()
    flash(request, "Sign-in protection saved.")
    return redirect("/admin#lockout")


@router.post("/settings/recovery")
async def settings_recovery(request: Request, db: Session = Depends(get_db)):
    if not recovery.signin_on(db):
        flash(request, "Password recovery is only used while sign-in is on.", "error")
        return redirect("/admin#settings")
    form = await request.form()
    from ..auth import verify_password
    user = db.scalars(select(User).where(User.username == request.session.get("user"))).first() \
        or db.scalars(select(User).order_by(User.id)).first()
    if not user or not verify_password(user.password_hash, form.get("password") or ""):
        flash(request, "Password recovery not changed: the current password is wrong.", "error")
        return redirect("/admin#recovery")
    email = (form.get("email") or "").strip()
    enabled = form.get("enabled") == "on"
    if enabled and ("@" not in email or "." not in email.split("@")[-1]):
        flash(request, "Enter the email address recovery codes should go to.", "error")
        return redirect("/admin#recovery")
    recovery.save(db, enabled, email)
    log_event(db, "settings", f"Password recovery by email: {'on – codes go to ' + email if enabled else 'off'}")
    db.commit()
    if enabled and not recovery.mail_ready(db):
        flash(request, "Saved, but recovery stays unavailable until the email server is set up in Backup alerts.", "error")
    else:
        flash(request, "Password recovery " + (f"on: codes go to {email}." if enabled else "off."))
    return redirect("/admin#recovery")


@router.post("/settings/lockout/clear")
async def lockout_clear(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    kind, key = form.get("kind"), form.get("key")
    signin_guard.clear(db, kind, key)
    log_event(db, "settings", "Sign-in lockout cleared: " +
              (f"{signin_guard.KINDS.get(kind, kind)} '{key}'" if kind else "all"))
    db.commit()
    flash(request, "Lockout cleared.")
    return redirect("/admin#lockout")


@router.post("/backup")
def backup_now(request: Request):
    try:
        path = backup.run_backup("manual")
        detail = backup.check_detail(path.name)
        flash(request, f"Backup saved and checked: {path.name} ({detail})." if detail
              else f"Backup saved: {path.name}")
    except Exception as e:  # noqa: BLE001
        flash(request, f"Backup failed: {e}", "error")
    return redirect("/admin")


@router.get("/reset")
def reset_form(request: Request, db: Session = Depends(get_db)):
    return render(request, "admin/reset.html", {"count": _count(db, Firearm),
                                                 "photos": _count(db, Photo)})


@router.post("/reset")
async def reset_submit(request: Request, db: Session = Depends(get_db)):
    form = await request.form(max_files=20000, max_fields=20000)
    if (form.get("confirm") or "").strip() != "RESET":
        flash(request, "Type RESET (in capitals) to confirm.", "error")
        return redirect("/admin/reset")
    from ..auth import check_guard
    if not check_guard(request, db, form.get("guard_password") or ""):
        flash(request, "Wrong password – nothing was deleted.", "error")
        return redirect("/admin/reset")
    skip_backup = form.get("skip_backup") == "on"
    if not skip_backup:
        try:
            path = backup.run_backup("before reset")
            flash(request, f"Backup saved first: {path.name}")
        except Exception as e:  # noqa: BLE001
            flash(request, f"Reset cancelled – the safety backup failed: {e}", "error")
            return redirect("/admin/reset")
    backup.reset_database(db)
    log_event(db, "reset", "Database reset – all firearms, photos, and lists removed")
    db.commit()
    from ..services import keycheck
    keycheck.check(db)
    flash(request, "The database is empty. You can now import the workbook.")
    return redirect("/import")


@router.get("/failed-signins")
def failed_signins(request: Request, page: int = 1, q: str = "", db: Session = Depends(get_db)):
    """Every failed or refused sign-in of the last 90 days: when, username, IP address, result."""
    from ..models import SigninAttempt
    signin_guard.purge_log(db)
    db.commit()
    per = 100
    query = select(SigninAttempt)
    q = q.strip()
    if q:
        like = f"%{q}%"
        query = query.where(SigninAttempt.username.ilike(like) | SigninAttempt.ip.ilike(like))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(SigninAttempt.id.desc()).offset((page - 1) * per).limit(per)).all()
    since = db.scalar(select(func.min(SigninAttempt.at)))
    return render(request, "admin/failed_signins.html", {
        "rows": rows, "page": page, "pages": max(1, (total + per - 1) // per), "total": total, "q": q,
        "outcomes": signin_guard.OUTCOMES, "keep_days": signin_guard.KEEP_DAYS, "since": since,
        "lockout_on": signin_guard.active()})


@router.get("/audit")
def audit(request: Request, page: int = 1, db: Session = Depends(get_db)):
    per = 100
    total = _count(db, AuditLog)
    rows = db.scalars(select(AuditLog).order_by(AuditLog.id.desc())
                      .offset((page - 1) * per).limit(per)).all()
    return render(request, "admin/audit.html", {"rows": rows, "page": page,
                                                "pages": max(1, (total + per - 1) // per)})


# ---- desktop editions only ----------------------------------------------------------
def _desktop_only():
    if not settings.is_desktop:
        from fastapi import HTTPException
        raise HTTPException(404)


def _fit_backups_only():
    """.fit backups (restore from the list, Show backup password): every edition since FIT 4."""


@router.post("/backup-folder")
async def backup_folder(request: Request):
    _desktop_only()
    form = await request.form()
    folder = (form.get("folder") or "").strip()
    if not folder:
        flash(request, "Choose a folder for backups.", "error")
        return redirect("/admin")
    # The person picks any folder of their own (a NAS share, a USB drive, a cloud folder), so there is no
    # fixed root to keep it inside – but it must be a full path, and not inside FIT's own data folder,
    # which a backup is meant to survive.
    p = Path(os.path.realpath(os.path.expanduser(folder)))
    data = Path(os.path.realpath(settings.data_dir))
    if "\x00" in folder or not Path(os.path.expanduser(folder)).is_absolute():
        flash(request, "Type the folder's full path, e.g. D:\\Backups\\FIT or /Volumes/NAS/FIT – or use Choose….", "error")
        return redirect("/admin")
    if p == data or data in p.parents:
        flash(request, "Choose a folder outside FIT's own data folder – a backup has to survive if that folder is lost.",
              "error")
        return redirect("/admin")
    try:
        p.mkdir(parents=True, exist_ok=True)
        test = p / ".fit-write-test"
        test.write_text("ok")
        test.unlink()
    except OSError as e:
        flash(request, f"FIT can't write to that folder: {e}", "error")
        return redirect("/admin")
    settings.backup_dir = p
    cfg = os.environ.get("FIT_DESKTOP_CONFIG")
    if cfg:
        data = json.loads(Path(cfg).read_text(encoding="utf-8")) if Path(cfg).exists() else {}
        data["backup_dir"] = str(p)
        Path(cfg).write_text(json.dumps(data, indent=2), encoding="utf-8")
    flash(request, f"Backups will be saved in {p}")
    return redirect("/admin")


@router.post("/restore")
async def restore_backup(request: Request):
    """Restore a desktop backup (.fit) through the normal Transfer import screen."""
    _fit_backups_only()
    form = await request.form()
    wanted = str(form.get("name") or "")
    # Only a .fit file that is actually in the backup folder: the name from the form is looked up in the
    # folder's own list, and the path used is the one FIT found there (never one built from the form).
    src = next((f for f in backup.fit_files() if f.name == wanted), None)
    if src is None:
        flash(request, "Backup file not found.", "error")
        return redirect("/admin")
    name = src.name
    token = secrets.token_hex(8)
    try:
        transfer.open_file(src, settings.backup_password, token)
    except transfer.TransferError as e:
        flash(request, f"{name}: {e}", "error")
        return redirect("/admin")
    return redirect(f"/admin/transfer/import/{token}")


@router.get("/backup-password")
def backup_password(request: Request):
    _fit_backups_only()
    return render(request, "admin/backup_password.html", {"password": settings.backup_password,
                                                          "edition": settings.edition})


# ---------------------------------------------------------------- settings
@router.post("/updates/check")
def updates_check(request: Request, db: Session = Depends(get_db)):
    info = updates.check_now(db)
    if info.get("error"):
        flash(request, f"Couldn't reach GitHub to check for updates: {info['error']}", "error")
    elif updates.newer(info.get("latest", "")):
        flash(request, f"FIT {info['latest']} is available – see below.")
    else:
        flash(request, f"You have the latest version (FIT {updates.__version__}).")
    return redirect("/admin#updates")


@router.post("/updates/install")
def updates_install(request: Request):
    from ..services import updater
    why = updater.start()
    if why:
        flash(request, why, "error")
        return redirect("/admin#updates")
    return redirect("/admin/updates/installing")


@router.get("/updates/installing")
def updates_installing(request: Request, db: Session = Depends(get_db)):
    from ..services import updater
    return render(request, "admin/updating.html", {"u": updates.status(db), "st": updater.state()})


@router.get("/updates/progress")
def updates_progress():
    from fastapi.responses import JSONResponse
    from ..services import updater
    return JSONResponse(updater.state(), headers={"Cache-Control": "no-store"})


@router.post("/settings/updates")
async def settings_updates(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    on = form.get("update_check") == "on"
    updates.set_enabled(db, on)
    log_event(db, "settings", f"Update check {'on' if on else 'off'}")
    db.commit()
    flash(request, "Update check " + ("turned on – FIT checks GitHub once a day." if on else "turned off."))
    return redirect("/admin#updates")


@router.post("/settings/display")
async def settings_display(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    v = {k: form.get(k) == "on" for k in ("hide_costs", "hide_sold", "hide_ammo", "hide_recent")}
    prefs_mod.save(db, dash_hide_costs=v["hide_costs"], dash_hide_sold=v["hide_sold"],
                   dash_hide_ammo=v["hide_ammo"], dash_hide_recent=v["hide_recent"])
    log_event(db, "settings", "Dashboard: " + ", ".join(
        f"{n} {'hidden' if v[k] else 'shown'}" for k, n in
        (("hide_costs", "costs"), ("hide_sold", "sold"), ("hide_ammo", "ammo"), ("hide_recent", "recently added"))))
    db.commit()
    flash(request, "Dashboard settings saved.")
    return redirect("/admin#settings")


@router.post("/settings/backup-schedule")
async def settings_backup_schedule(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    every = form.get("backup_every") if form.get("backup_every") in prefs_mod.BACKUP_EVERY else "daily"
    def num(name, default):
        try:
            return int(form.get(name) or default)
        except ValueError:
            return default
    days = max(1, min(365, num("backup_days", 3)))
    keep = max(1, min(prefs_mod.KEEP_MAX, num("backup_keep", settings.backup_keep)))
    prefs_mod.save(db, backup_every=every, backup_days=days, backup_keep=keep)
    p = prefs_mod.load(db)
    label = prefs_mod.backup_label(p)
    log_event(db, "settings", f"Backups: {label}, keep {keep}")
    db.commit()
    n_old = max(0, len(backup.list_backups()) - keep)
    flash(request, f"Backups: {label.lower()}, keeping the last {keep}." +
          (f" The {n_old} oldest will be removed after the next backup." if n_old else ""))
    return redirect("/admin")


@router.post("/settings/session")
async def settings_session(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    try:
        hours = int(form.get("session_hours") or 12)
    except ValueError:
        hours = 12
    if hours not in prefs_mod.SESSION_CHOICES:
        hours = 12
    prefs_mod.save(db, session_hours=hours)
    log_event(db, "settings", f"Sign-in lasts at most {prefs_mod.hours_label(hours)}")
    db.commit()
    flash(request, f"A sign-in now lasts at most {prefs_mod.hours_label(hours)}, active or not.")
    return redirect("/admin#settings")


@router.post("/settings/signout-all")
async def signout_all(request: Request, db: Session = Depends(get_db)):
    p = prefs_mod.load(db)
    prefs_mod.save(db, session_epoch=p.session_epoch + 1)
    log_event(db, "signout-all", "Signed out on every device")
    db.commit()
    request.session.clear()
    return redirect("/login?expired=4")


@router.post("/settings/idle")
async def settings_idle(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    try:
        minutes = int(form.get("idle_minutes") or 0)
    except ValueError:
        minutes = 0
    if minutes not in prefs_mod.IDLE_CHOICES:
        minutes = 30
    prefs_mod.save(db, idle_minutes=minutes)
    log_event(db, "settings", f"Idle sign-out: {prefs_mod.idle_label(minutes)}")
    db.commit()
    flash(request, "Idle sign-out: " + ("off – FIT won't sign you out" if not minutes
                                        else f"after {prefs_mod.idle_label(minutes)} without activity") + ".")
    return redirect("/admin#settings")


def _matching_user(db: Session, username: str, password: str):
    from ..auth import verify_password
    q = select(User)
    if username:
        q = q.where(User.username == username)
    for u in db.scalars(q):
        if verify_password(u.password_hash, password):
            return u
    return None


@router.post("/settings/signin-off")
async def signin_off(request: Request, db: Session = Depends(get_db)):
    import time
    form = await request.form()
    user = _matching_user(db, request.session.get("user") or "", form.get("password") or "")
    if not user:
        time.sleep(1)
        log_event(db, "guard-failed", "Wrong password when turning sign-in off")
        db.commit()
        flash(request, "Wrong password – sign-in is still on.", "error")
        return redirect("/admin#settings")
    prefs_mod.save(db, login_required=False, setup_done=True)
    log_event(db, "signin-off", f"Sign-in turned off by '{user.username}'")
    db.commit()
    request.session.clear()
    flash(request, "Sign-in is off. FIT now opens without a username and password.")
    return redirect("/admin#settings")


@router.post("/settings/signin-on")
async def signin_on(request: Request, db: Session = Depends(get_db)):
    import time
    from ..auth import hash_password
    form = await request.form()
    username = (form.get("username") or "").strip()
    password, confirm = form.get("password") or "", form.get("confirm") or ""
    if _count(db, User):
        user = _matching_user(db, username, password)
        if not user:
            time.sleep(1)
            log_event(db, "guard-failed", "Wrong username or password when turning sign-in on")
            db.commit()
            flash(request, "Wrong username or password – sign-in is still off.", "error")
            return redirect("/admin#settings")
    else:
        error = None
        if not username:
            error = "Enter a username."
        elif len(password) < 10:
            error = "Password must be at least 10 characters."
        elif password != confirm:
            error = "Passwords do not match."
        if error:
            flash(request, error + " Sign-in is still off.", "error")
            return redirect("/admin#settings")
        user = User(username=username, password_hash=hash_password(password))
        db.add(user)
        log_event(db, "setup", f"Admin account '{username}' created")
    prefs_mod.save(db, login_required=True, setup_done=True)
    log_event(db, "signin-on", f"Sign-in turned on for '{user.username}'")
    db.commit()
    from ..auth import session_version
    request.session["user"] = user.username
    request.session["pwv"] = session_version(user)
    request.session["last"] = request.session["start"] = time.time()
    request.session["epoch"] = prefs_mod.load(db).session_epoch
    flash(request, f"Sign-in is on. You're signed in as {user.username}.")
    return redirect("/admin#settings")

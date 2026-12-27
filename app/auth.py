import hashlib
import time

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, InvalidHashError
from fastapi import APIRouter, Depends, Form, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import prefs as prefs_mod
from .audit import NO_SIGNIN, log_event
from .config import settings
from .db import get_db
from .models import User
from .web import flash, redirect, render

router = APIRouter()
hasher = PasswordHasher()

PUBLIC_PREFIXES = ("/login", "/setup", "/static/", "/healthz", "/forgot-password", "/reset-password",
                   "/desktop/quit")


def hash_password(pw: str) -> str:
    return hasher.hash(pw)


def session_version(user) -> str:
    """A short fingerprint of the account's password hash, kept in the session at sign-in. When
    the password changes (reset, Change password, set-password on the server), every session made
    with the old password stops matching and is signed out."""
    return hashlib.sha256((user.password_hash or "").encode()).hexdigest()[:16]


def _session_valid(username: str, version) -> bool:
    from .db import SessionLocal
    with SessionLocal() as db:
        u = db.scalars(select(User).where(User.username == username)).first()
        return bool(u) and version == session_version(u)


def verify_password(hash_: str, pw: str) -> bool:
    try:
        return hasher.verify(hash_, pw)
    except (VerifyMismatchError, InvalidHashError):
        return False


async def auth_middleware(request: Request, call_next):
    path = request.url.path
    if path.startswith(("/static/", "/healthz")):
        return await call_next(request)
    prefs = prefs_mod.load()
    request.state.prefs = prefs
    if path.startswith(PUBLIC_PREFIXES):
        return await call_next(request)
    # Desktop app: the launcher fetches files from its own local server (for native Save
    # dialogs) using a secret that exists only inside the running app.
    token = settings.desktop_token
    if token and request.headers.get("x-fit-desktop") == token and request.client \
            and request.client.host in ("127.0.0.1", "::1"):
        return await call_next(request)
    sess = request.session
    if prefs.login_off and prefs.setup_done and not sess.get("user"):
        # Sign-in turned off (Admin → Sign-in): open straight away.
        NO_SIGNIN.set(True)
        return await call_next(request)
    now = time.time()
    if not sess.get("user"):
        nxt = path if request.method == "GET" else "/"
        return redirect(f"/login?next={nxt}")
    if prefs.idle_minutes and now - sess.get("last", now) > prefs.idle_minutes * 60:
        sess.clear()
        return redirect("/login?expired=1")
    if sess.get("epoch", 0) != prefs.session_epoch:
        sess.clear()                       # Admin → Sign out everywhere
        return redirect("/login?expired=4")
    started = sess.setdefault("start", now)
    if now - started > prefs.session_hours * 3600:
        sess.clear()                       # Admin → Sign-in lasts at most …
        return redirect("/login?expired=5")
    if not _session_valid(sess["user"], sess.get("pwv")):
        # the password was changed (or the account removed) since this session signed in
        sess.clear()
        return redirect("/login?expired=2")
    sess["last"] = now
    return await call_next(request)


def password_guard_needed(request: Request, db: Session) -> bool:
    """Docker with sign-in turned off: destructive actions still need the password."""
    p = getattr(request.state, "prefs", None) or prefs_mod.load(db)
    return (not settings.is_desktop and p.login_off and not request.session.get("user")
            and _user_count(db) > 0)


def check_guard(request: Request, db: Session, password: str) -> bool:
    """True if the action may go ahead (no guard needed, or the password is right)."""
    if not password_guard_needed(request, db):
        return True
    ok = any(verify_password(u.password_hash, password or "") for u in db.scalars(select(User)))
    if not ok:
        time.sleep(1)
        log_event(db, "guard-failed", "Wrong password for a protected action")
        db.commit()
    return ok


@router.post("/prefs/theme")
def save_theme(theme: str = Form(...)):
    from fastapi.responses import JSONResponse
    from .web import set_theme
    return JSONResponse({"theme": set_theme(theme)})


def _user_count(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(User)) or 0


def _setup_done(db: Session) -> bool:
    return _user_count(db) > 0 or prefs_mod.load(db).setup_done


@router.get("/setup")
def setup_form(request: Request, db: Session = Depends(get_db)):
    if _setup_done(db):
        return redirect("/login")
    return render(request, "auth/setup.html", {"require": True, "desktop": settings.is_desktop})


@router.post("/setup")
async def setup_submit(request: Request, db: Session = Depends(get_db)):
    if _setup_done(db):
        return redirect("/login")
    form = await request.form()
    # Only the setup page's own switch can turn sign-in off (a request without it keeps sign-in on).
    require = form.get("require_signin") == "on" or form.get("signin_switch") != "1"
    username = (form.get("username") or "").strip()
    password, confirm = form.get("password") or "", form.get("confirm") or ""
    # Desktop with sign-in off: no account needed. Docker always keeps a password, because
    # Reset, Restore/Replace and turning sign-in back on still ask for it.
    need_account = require or not settings.is_desktop
    error = None
    if need_account:
        if not username:
            error = "Enter a username."
        elif len(password) < 10:
            error = "Password must be at least 10 characters."
        elif password != confirm:
            error = "Passwords do not match."
    if error:
        return render(request, "auth/setup.html", {"error": error, "username": username,
                                                    "require": require, "desktop": settings.is_desktop})
    if need_account:
        db.add(User(username=username, password_hash=hash_password(password)))
        log_event(db, "setup", f"Admin account '{username}' created")
    prefs_mod.save(db, login_required=require, setup_done=True)
    if not require:
        log_event(db, "signin-off", "Set up with sign-in turned off")
    db.commit()
    if require:
        flash(request, "Admin account created. Please sign in.")
        return redirect("/login")
    flash(request, "FIT is ready. Sign-in is turned off – you can turn it on in Admin → Settings.")
    return redirect("/")


@router.get("/login")
def login_form(request: Request, expired: int = 0, next: str = "/", db: Session = Depends(get_db)):
    p = prefs_mod.load(db)
    if p.login_off and p.setup_done:
        return redirect("/")
    if not _user_count(db):
        return redirect("/setup")
    msg = {1: "You were signed out after a period of inactivity.",
           2: "The password was changed – please sign in again.",
           3: "That page had expired – please try again.",
           4: "You were signed out on every device.",
           5: "Your sign-in reached its time limit – please sign in again."}.get(expired)
    from .services import recovery
    return render(request, "auth/login.html", {"info": msg, "next": next,
                                               "recovery": recovery.active(db)})


@router.post("/login")
def login_submit(request: Request, username: str = Form(...), password: str = Form(...),
                 next: str = Form("/"), db: Session = Depends(get_db)):
    from .services import signin_guard as guard
    ip = request.client.host if request.client else "unknown"
    wait, why = guard.blocked(db, username, ip)
    if wait:
        # locked: the password isn't even checked
        log_event(db, "login-blocked", f"Sign-in refused for '{username.strip()[:100]}' from {ip} "
                                       f"({guard.KINDS[why].lower()} locked, {guard.human(wait)} left)")
        guard.log_attempt(db, username, ip, "refused")
        db.commit()
        return render(request, "auth/login.html",
                      {"error": f"Too many failed sign-ins. Try again in {guard.human(wait)}.",
                       "next": next, "recovery": _recovery_on(db)}, status_code=429)
    user = db.scalars(select(User).where(User.username == username.strip())).first()
    if not user or not verify_password(user.password_hash, password):
        time.sleep(1)
        locked = guard.record_failure(db, username, ip)
        note = f"; sign-in locked for {guard.human(locked)}" if locked else ""
        log_event(db, "login-failed", f"Failed sign-in for '{username.strip()[:100]}' from {ip}{note}")
        guard.log_attempt(db, username, ip, "locked" if locked else "wrong")
        db.commit()
        msg = "Wrong username or password."
        if locked:
            msg += f" Too many failed sign-ins – try again in {guard.human(locked)}."
        return render(request, "auth/login.html", {"error": msg, "next": next,
                                                   "recovery": _recovery_on(db)},
                      status_code=429 if locked else 401)
    guard.record_success(db, username, ip)
    if hasher.check_needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    request.session.clear()
    request.session["user"] = user.username
    request.session["pwv"] = session_version(user)
    request.session["last"] = request.session["start"] = time.time()
    request.session["epoch"] = prefs_mod.load(db).session_epoch
    log_event(db, "login", f"'{user.username}' signed in")
    db.commit()
    if not next.startswith("/") or next.startswith("//"):
        next = "/"
    return redirect(next)


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    p = prefs_mod.load()
    return redirect("/" if p.login_off and p.setup_done else "/login")


@router.get("/account")
def account_form(request: Request):
    return render(request, "auth/account.html")


@router.post("/account")
def account_submit(request: Request, current: str = Form(...), password: str = Form(...),
                   confirm: str = Form(...), db: Session = Depends(get_db)):
    user = db.scalars(select(User).where(User.username == request.session.get("user"))).first()
    if not user and prefs_mod.load(db).login_off:
        user = db.scalars(select(User).order_by(User.id)).first()
    error = None
    if not user or not verify_password(user.password_hash, current):
        error = "Current password is wrong."
    elif len(password) < 10:
        error = "New password must be at least 10 characters."
    elif password != confirm:
        error = "New passwords do not match."
    if error:
        return render(request, "auth/account.html", {"error": error})
    user.password_hash = hash_password(password)
    log_event(db, "password", f"Password changed for '{user.username}'")
    db.commit()
    if request.session.get("user") == user.username:
        request.session["pwv"] = session_version(user)       # this session stays signed in
    from .services import recovery
    recovery.password_changed(db, user.username, "in Change password",
                              request.client.host if request.client else "")
    flash(request, "Password changed. Any other signed-in sessions were signed out.")
    return redirect("/")


def _recovery_on(db) -> bool:
    from .services import recovery
    return recovery.active(db)


# ---- password recovery by email (Docker, 2.3) -------------------------------------------------
@router.get("/forgot-password")
def forgot_form(request: Request, db: Session = Depends(get_db)):
    if not _recovery_on(db):
        return redirect("/login")
    return render(request, "auth/forgot.html", {})


@router.post("/forgot-password")
def forgot_submit(request: Request, username: str = Form(...), db: Session = Depends(get_db)):
    from .services import recovery
    from .services import signin_guard as guard
    if not _recovery_on(db):
        return redirect("/login")
    ip = request.client.host if request.client else "unknown"
    wait, _ = guard.blocked(db, username, ip)
    if not wait:
        recovery.request_code(db, username, ip)
        db.commit()
    time.sleep(0.5)
    # the same answer whether or not the account exists
    flash(request, "If that account exists, a recovery code has been emailed to the recovery address. "
                   f"It works for {recovery.CODE_MINUTES} minutes.")
    return redirect(f"/reset-password?username={username.strip()[:100]}")


@router.get("/reset-password")
def reset_form(request: Request, username: str = "", db: Session = Depends(get_db)):
    if not _recovery_on(db):
        return redirect("/login")
    return render(request, "auth/reset.html", {"username": username})


@router.post("/reset-password")
def reset_submit(request: Request, username: str = Form(...), code: str = Form(...),
                 password: str = Form(...), confirm: str = Form(...), db: Session = Depends(get_db)):
    from .services import recovery
    from .services import signin_guard as guard
    if not _recovery_on(db):
        return redirect("/login")
    ip = request.client.host if request.client else "unknown"
    ctx = {"username": username}
    wait, why = guard.blocked(db, username, ip)
    if wait:
        guard.log_attempt(db, username, ip, "refused")
        db.commit()
        return render(request, "auth/reset.html",
                      {**ctx, "error": f"Too many failed attempts. Try again in {guard.human(wait)}."},
                      status_code=429)
    if len(password) < 10:
        return render(request, "auth/reset.html", {**ctx, "error": "New password must be at least 10 characters."})
    if password != confirm:
        return render(request, "auth/reset.html", {**ctx, "error": "New passwords do not match."})
    user = recovery.check_code(db, username, code)
    if not user:
        time.sleep(1)
        locked = guard.record_failure(db, username, ip)
        guard.log_attempt(db, username, ip, "code")
        log_event(db, "reset-failed", f"Wrong or expired recovery code for '{username.strip()[:100]}' from {ip}")
        db.commit()
        msg = "That code is wrong or has expired. Ask for a new one if needed."
        if locked:
            msg += f" Too many failed attempts – try again in {guard.human(locked)}."
        return render(request, "auth/reset.html", {**ctx, "error": msg}, status_code=429 if locked else 401)
    user.password_hash = hash_password(password)
    guard.record_success(db, username, ip)
    log_event(db, "password", f"Password reset with an emailed recovery code for '{user.username}' from {ip}")
    db.commit()
    recovery.password_changed(db, user.username, "with an emailed recovery code", ip)
    request.session.clear()
    flash(request, "Password changed. Sign in with the new password.")
    return redirect("/login")

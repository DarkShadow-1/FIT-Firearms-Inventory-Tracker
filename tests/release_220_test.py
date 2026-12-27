"""2.2: backup checks, backup alerts (webhook / ntfy / email), security headers and the sign-in lockout.
Run:  python tests/release_220_test.py      (fresh SQLite database, Docker edition, in a temp folder)
Email is tested only if aiosmtpd is installed (pip install aiosmtpd)."""
import json
import os
import re
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

tmp = tempfile.mkdtemp(prefix="fit-220-")
os.environ.update({
    "DATABASE_URL": f"sqlite:///{tmp}/fit.db", "FIT_EDITION": "docker",
    "FIT_SESSION_SECRET": "s" * 40, "FIT_ENCRYPTION_KEY": "k" * 40,
    "FIT_DATA_DIR": f"{tmp}/data", "FIT_BACKUP_DIR": f"{tmp}/bk", "FIT_BACKUPS_ENABLED": "true",
    "FIT_BACKUP_PASSWORD": "backup-pw-123", "FIT_SECURE_COOKIES": "false",
})
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from csrf_client import TestClient  # noqa: E402

from app.db import SessionLocal, init_database  # noqa: E402
init_database()
from app.main import app  # noqa: E402
from app.services import alerts, backup, signin_guard  # noqa: E402

fails = []


def ok(cond, msg):
    print(("  PASS " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)


def flashes(r):
    return [re.sub(r"<[^>]+>", "", x).strip() for x in re.findall(r'class="flash[^"]*">(.*?)</div>', r.text, re.S)]


# ---------------------------------------------------------------- a fake webhook server
got = []


class Hook(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        got.append({"path": self.path, "headers": dict(self.headers), "body": body})
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *a):
        pass


srv = HTTPServer(("127.0.0.1", 0), Hook)
threading.Thread(target=srv.serve_forever, daemon=True).start()
HOOK = f"http://127.0.0.1:{srv.server_port}"


def wait_for(n, timeout=5):
    t = time.time()
    while len(got) < n and time.time() - t < timeout:
        time.sleep(0.05)
    return len(got) >= n


c = TestClient(app, client=("203.0.113.7", 5000))
c.post("/setup", data={"username": "dave", "password": "correct-horse-battery",
                       "confirm": "correct-horse-battery", "signin_switch": "1", "require_signin": "on"})
c.post("/logout")

print("Security headers")
r = c.get("/login")
csp = r.headers.get("content-security-policy", "")
ok("script-src 'self' 'nonce-" in csp and "unsafe-eval" not in csp and "frame-ancestors 'self'" in csp,
   "CSP on pages (Docker: no unsafe-eval)")
for h, v in (("x-content-type-options", "nosniff"), ("x-frame-options", "SAMEORIGIN"),
             ("referrer-policy", "same-origin"), ("cross-origin-opener-policy", "same-origin")):
    ok(r.headers.get(h) == v, f"{h}: {v}")
ok("strict-transport-security" not in r.headers, "no HSTS over plain HTTP")
rs = TestClient(app, base_url="https://testserver").get("/login")
ok(rs.headers.get("strict-transport-security") == "max-age=31536000", "HSTS over HTTPS")
ok(c.get("/static/fit.js").headers.get("x-content-type-options") == "nosniff", "headers on static files")
nonce = re.search(r"'nonce-([^']+)'", csp).group(1)
from html.parser import HTMLParser  # noqa: E402


class _Scripts(HTMLParser):
    """The page's inline <script> tags (an HTML parser, not a regular expression)."""
    def __init__(self):
        super().__init__()
        self.inline = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "script" and "src" not in a:
            self.inline.append(a.get("nonce"))


sp = _Scripts()
sp.feed(r.text)
ok(all(n == nonce for n in sp.inline), "every inline script carries the page's nonce")
ok(" onchange=" not in c.get("/login").text, "no inline event handlers")

print("Sign-in lockout (defaults: per username 5 free, per IP 10 free, 30 s doubling, max 15 min)")
def login(user, pw, ip="203.0.113.7"):
    cl = TestClient(app, client=(ip, 5000))
    return cl.post("/login", data={"username": user, "password": pw, "next": "/"}, follow_redirects=False)

codes = [login("dave", "wrong").status_code for _ in range(5)]
ok(codes == [401] * 5, f"5 free wrong passwords ({codes})")
r = login("dave", "wrong")
ok(r.status_code == 429 and "try again in 30 s" in r.text, "6th wrong password: locked for 30 s")
r = login("dave", "correct-horse-battery")
ok(r.status_code == 429 and "Too many failed sign-ins" in r.text, "while locked, even the right password is refused")
ok(login("dave", "correct-horse-battery", ip="198.51.100.9").status_code == 429,
   "the username lock applies from any address")
real = time.time
signin_guard.time.time = lambda: real() + 31
r = login("dave", "wrong")
ok(r.status_code == 429 and "1 min" in r.text, "after the wait, the next failure locks for 1 min (doubled)")
signin_guard.time.time = lambda: real() + 31 + 61
r = login("dave", "correct-horse-battery")
ok(r.status_code == 303, "after that wait, the right password works")
with SessionLocal() as db:
    ok(not [x for x in signin_guard.current(db) if x["key"] == "dave"], "success clears the username's count")
signin_guard.time.time = real

for i in range(10):
    login(f"nobody{i}", "x", ip="192.0.2.50")
r = login("someone-else", "x", ip="192.0.2.50")
ok(r.status_code == 429, "per IP: 11th failure from one address (different usernames) is locked")
ok(login("dave", "correct-horse-battery", ip="192.0.2.51").status_code == 303, "another address isn't affected")

with SessionLocal() as db:
    from app.models import SigninFailure
    db.add(SigninFailure(kind="user", key="old-one", failures=3, last_failed=time.time() - 30 * 3600, blocked_until=0))
    db.commit()
    signin_guard.current(db)
    ok(db.get(SigninFailure, ("user", "old-one")) is None, "counts past 'forget after' are deleted, not just hidden")

print("Admin: sign-in protection settings")
admin = TestClient(app, client=("10.0.0.2", 5000))
admin.post("/login", data={"username": "dave", "password": "correct-horse-battery", "next": "/"})
page = admin.get("/admin").text
ok('id="lockout"' in page and "Current counts" in page and "192.0.2.50" in page,
   "Admin shows the settings and recent failures")
ok("30 s, 1 min, 2 min, 4 min, 8 min, 15 min" in page, "Admin shows the resulting waits")
r = admin.post("/admin/settings/lockout", data={
    "user_enabled": "on", "user_free": "2", "user_delay": "10", "user_mode": "add", "user_growth": "20",
    "user_max": "1", "user_forget_hours": "1",
    "ip_free": "3", "ip_delay": "5", "ip_mode": "multiply", "ip_growth": "3", "ip_max": "2", "ip_forget_hours": "5"})
with SessionLocal() as db:
    cfg = signin_guard.load(db)
ok(cfg["user"] == {"enabled": True, "free": 2, "delay": 10, "mode": "add", "growth": 20.0, "max": 60,
                   "forget_hours": 1} and cfg["ip"]["enabled"] is False, f"settings saved ({cfg})")
ok(signin_guard.schedule(cfg["user"], 5) == [10, 30, 50, 60, 60], "add mode: 10 s, +20 s each, max 1 min")
codes = [login("eve", "x", ip="192.0.2.60").status_code for _ in range(3)]
ok(codes == [401, 401, 429], f"new settings used: 2 free, then locked ({codes})")
codes = [login(f"u{i}", "x", ip="192.0.2.61").status_code for i in range(12)]
ok(429 not in codes, "per-IP lockout turned off")
admin.post("/admin/settings/lockout/clear", data={"kind": "user", "key": "eve"})
ok(login("eve", "x", ip="192.0.2.60").status_code == 401, "Clear removes a lock")
admin.post("/admin/settings/lockout/clear", data={})
with SessionLocal() as db:
    ok(signin_guard.current(db) == [], "Clear all")
admin.post("/admin/settings/lockout", data={})          # everything off
ok(all(login("dave", "x").status_code == 401 for _ in range(8)), "lockout off: no limit")
with SessionLocal() as db:
    signin_guard.save(db, signin_guard.defaults()); signin_guard.clear(db); db.commit()
with SessionLocal() as db:
    audit = [a.summary or "" for a in db.query(__import__("app.models", fromlist=["AuditLog"]).AuditLog).all()]
ok(any("from 192.0.2.60" in a for a in audit) and any("locked for" in a for a in audit),
   "audit log records the address and lockouts")

print("Failed sign-ins page (kept 90 days)")
page = admin.get("/admin").text
ok('href="/admin/failed-signins"' in page, "Admin has a Failed sign-ins button")
r = admin.get("/admin/failed-signins")
ok(r.status_code == 200 and "203.0.113.7" in r.text and "192.0.2.50" in r.text and "nobody3" in r.text,
   "page lists username and IP address of each attempt")
ok("Refused – locked" in r.text and "Wrong – sign-in locked" in r.text and "Wrong username or password" in r.text,
   "each attempt's result is shown")
ok(re.search(r"<td class=\"nowrap\">\d\d/\d\d/\d{4}</td><td class=\"nowrap\">\d\d:\d\d:\d\d [AP]M</td>", r.text),
   "date and time columns")
r = admin.get("/admin/failed-signins?q=192.0.2.50")
ok("192.0.2.50" in r.text and "203.0.113.7" not in r.text, "filter by IP address")
from datetime import datetime as _dt, timedelta as _td, timezone as _tz
from app.models import AuditLog, SigninAttempt
with SessionLocal() as db:
    old = _dt.now(_tz.utc) - _td(days=91)
    db.add(SigninAttempt(at=old, username="ancient", ip="10.9.9.9", outcome="wrong"))
    db.add(AuditLog(timestamp=old, action="login-failed", summary="Failed sign-in for 'ancient' from 10.9.9.9"))
    db.add(AuditLog(timestamp=old, action="settings", summary="an old non-sign-in entry"))
    db.commit()
r = admin.get("/admin/failed-signins")
with SessionLocal() as db:
    ok(not db.query(SigninAttempt).filter_by(username="ancient").count()
       and not db.query(AuditLog).filter(AuditLog.summary.like("%ancient%")).count(),
       "entries older than 90 days deleted (log and audit-log lines)")
    ok(db.query(AuditLog).filter_by(summary="an old non-sign-in entry").count() == 1,
       "other old audit entries are kept")
from app.web import fmt_date
naive_utc = _dt(2026, 7, 4, 16, 0, 0)
ok(fmt_date(naive_utc) == naive_utc.replace(tzinfo=_tz.utc).astimezone().strftime("%m/%d/%Y %I:%M %p"),
   "times from SQLite (UTC without a zone) are shown in local time")

print("Backup check")
p = backup.run_backup("test")
ok(p.exists() and backup.verify_desktop(p).startswith("complete"), f"backup written and checked ({p.name})")
# a cut-off backup file is detected
cut = p.with_name("cut.fit"); cut.write_bytes(p.read_bytes()[:-100])
try:
    backup.verify_desktop(cut); ok(False, "cut-off file detected")
except backup.BackupError as e:
    ok("incomplete" in str(e) or "damaged" in str(e), f"cut-off file detected ({e})")
cut.unlink()

print("Backup alerts: webhook (Home Assistant JSON)")
r = admin.post("/admin/settings/alerts", data={"webhook_type": "home_assistant", "webhook_url": HOOK + "/api/webhook/fit",
                                              "overdue_hours": "2", "on_recovery": "on", "action": "test"},
               follow_redirects=True)
ok(wait_for(1) and json.loads(got[0]["body"])["event"] == "test", "test alert received")
ok(any("Test alert via Webhook: sent" in f for f in flashes(r)), "Admin says the test was sent")
orig = backup._run_backup
backup._run_backup = lambda reason: (_ for _ in ()).throw(backup.BackupError("disk on fire"))
for _ in range(2):
    try:
        backup.run_backup("test")
    except backup.BackupError:
        pass
ok(wait_for(2), "failure alert received")
time.sleep(0.5)
body = json.loads(got[1]["body"])
ok(body["event"] == "failed" and "disk on fire" in body["message"] and body["title"] == "FIT backup failed",
   "failure alert has the error")
ok(len(got) == 2, "a repeated failure within 12 hours isn't sent again")
backup._run_backup = orig
backup.run_backup("test")
ok(wait_for(3) and json.loads(got[2]["body"])["event"] == "recovered", "'working again' alert after a success")
backup.run_backup("test")
time.sleep(0.5)
ok(len(got) == 3, "no alert for an ordinary successful backup")

print("Overdue alert")
with SessionLocal() as db:
    alerts.check_overdue(db, "2020-01-01T00:00:00")
ok(wait_for(4) and json.loads(got[3]["body"])["event"] == "overdue", "overdue alert sent")
with SessionLocal() as db:
    alerts.check_overdue(db, "2020-01-01T00:00:00")
    alerts.check_overdue(db, time.strftime("%Y-%m-%dT%H:%M:%S"))
time.sleep(0.5)
ok(len(got) == 4, "overdue alert at most once a day; recent backup = no alert")

print("ntfy format")
with SessionLocal() as db:
    cfg = alerts.load(db)
cfg.update(webhook_type="ntfy", webhook_url=HOOK + "/fit-topic")
res = alerts.send(cfg, "failed", "FIT backup failed", "Something broke")
ok(wait_for(5) and got[4]["body"] == b"Something broke" and got[4]["headers"].get("Title") == "FIT backup failed"
   and got[4]["headers"].get("Priority") == "high", "ntfy: text body with Title and Priority headers")

print("Email")
try:
    from aiosmtpd.controller import Controller
except ImportError:
    Controller = None
if Controller:
    mails = []

    class H:
        async def handle_DATA(self, server, session, envelope):
            mails.append(envelope)
            return "250 OK"
    import socket
    so = socket.socket(); so.bind(("127.0.0.1", 0)); port = so.getsockname()[1]; so.close()
    ctl = Controller(H(), hostname="127.0.0.1", port=port)
    ctl.start()
    r = admin.post("/admin/settings/alerts", data={
        "webhook_url": "", "email_to": "dave@example.com", "email_from": "fit@example.com",
        "smtp_host": "127.0.0.1", "smtp_port": str(port),
        "smtp_security": "none", "smtp_user": "", "smtp_password": "s3cret-app-pw",
        "overdue_hours": "0", "action": "test"}, follow_redirects=True)
    ok(mails and "FIT test alert" in mails[0].content.decode() and mails[0].rcpt_tos == ["dave@example.com"],
       "test email delivered")
    with SessionLocal() as db:
        raw = db.get(__import__("app.models", fromlist=["AppMeta"]).AppMeta, "alerts").value
    ok("s3cret-app-pw" not in raw and alerts.load(SessionLocal()).get("smtp_password") == "s3cret-app-pw",
       "SMTP password stored encrypted")
    page = admin.get("/admin").text
    ok("s3cret-app-pw" not in page and "(saved – leave blank to keep)" in page, "password never shown on the page")
    ctl.stop()
else:
    print("  (skipped – aiosmtpd not installed)")

r = admin.post("/admin/settings/alerts", data={"webhook_url": "ftp://x", "action": "save"}, follow_redirects=True)
ok(any("must start with http" in f for f in flashes(r)), "a bad webhook address is refused")

print("\nRESULT:", "FAILED – " + "; ".join(fails) if fails else "PASSED")
sys.exit(1 if fails else 0)

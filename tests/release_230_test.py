"""2.3: backup check shown, dashboard switches, backup schedule and keep, password recovery by email.
Run:  python tests/release_230_test.py      (fresh SQLite database, Docker edition; needs aiosmtpd)"""
import json
import os
import re
import socket
import sys
import tempfile
import time
from datetime import date, datetime, timedelta

tmp = tempfile.mkdtemp(prefix="fit-230-")
os.environ.update({
    "DATABASE_URL": f"sqlite:///{tmp}/fit.db", "FIT_EDITION": "docker",
    "FIT_SESSION_SECRET": "s" * 40, "FIT_ENCRYPTION_KEY": "k" * 40,
    "FIT_DATA_DIR": f"{tmp}/data", "FIT_BACKUP_DIR": f"{tmp}/bk", "FIT_BACKUPS_ENABLED": "true",
    "FIT_BACKUP_PASSWORD": "backup-pw-123", "FIT_SECURE_COOKIES": "false",
})
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from aiosmtpd.controller import Controller  # noqa: E402
from csrf_client import TestClient  # noqa: E402

from app import prefs as prefs_mod  # noqa: E402
from app.db import SessionLocal, init_database  # noqa: E402
init_database()
from app.main import app  # noqa: E402
from app.models import AuditLog, Caliber, Firearm, Manufacturer, Style  # noqa: E402
from app.services import alerts, backup, recovery  # noqa: E402

fails = []


def ok(cond, msg):
    print(("  PASS " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)


def flashes(r):
    return [re.sub(r"<[^>]+>", "", x).strip() for x in re.findall(r'class="flash[^"]*">(.*?)</div>', r.text, re.S)]


mails = []


class H:
    async def handle_DATA(self, server, session, envelope):
        mails.append(envelope.content.decode("utf-8", "replace"))
        return "250 OK"


so = socket.socket(); so.bind(("127.0.0.1", 0)); PORT = so.getsockname()[1]; so.close()
ctl = Controller(H(), hostname="127.0.0.1", port=PORT, ready_timeout=60,
                 server_hostname="fit-test")   # no slow host-name lookup (macOS build machines)
ctl.start()


def wait_mail(n, timeout=60):   # slow host-name lookups on some build machines
    t = time.time()
    while len(mails) < n and time.time() - t < timeout:
        time.sleep(0.05)
    return len(mails) >= n


PW = "correct-horse-battery"
c = TestClient(app, client=("203.0.113.7", 5000))
c.post("/setup", data={"username": "dave", "password": PW, "confirm": PW, "signin_switch": "1", "require_signin": "on"})
c.post("/login", data={"username": "dave", "password": PW, "next": "/"})

with SessionLocal() as db:
    st, mf, cal = Style(name="Pistol"), Manufacturer(name="Glock"), Caliber(name="9mm")
    db.add_all([st, mf, cal]); db.flush()
    db.add(Firearm(record_number="R-1", style_id=st.id, manufacturer_id=mf.id, caliber_id=cal.id, model="19"))
    db.commit()

print("Backup check shown")
r = c.post("/admin/backup", follow_redirects=True)
f = " ".join(flashes(r))
ok("Backup saved and checked:" in f and "files" in f, f"Back up now says it was checked ({f[:110]})")
page = c.get("/admin").text
ok("✓ Passed" in page and "Last check" in page, "Admin → Backups shows 'Last check: ✓ Passed'")
ok("✓ checked" in page, "each checked backup has a ✓ in the list")
with SessionLocal() as db:
    a = db.query(AuditLog).filter_by(action="backup").order_by(AuditLog.id.desc()).first()
ok(a and "checked:" in a.summary, f"audit log entry says checked ({a.summary if a else ''})")
orig = backup.verify_desktop
backup.verify_desktop = lambda p: (_ for _ in ()).throw(backup.BackupError("Backup check failed: the data is missing"))
r = c.post("/admin/backup", follow_redirects=True)
backup.verify_desktop = orig
page = c.get("/admin").text
ok("✗ Failed" in page and "Backup check failed" in " ".join(flashes(r)), "a failed check shows '✗ Failed'")
c.post("/admin/backup")

print("Dashboard switches")
d = c.get("/").text
ok("Ammo on hand" in d and "Recently added" in d, "both shown by default")
c.post("/admin/settings/display", data={"hide_ammo": "on", "hide_recent": "on"})
d = c.get("/").text
ok("Ammo on hand" not in d and "Recently added" not in d and "Getting started" not in d,
   "Hide Ammo on hand / Hide Recently added")
ok("Cost of active firearms" in d and "Sold" in d, "other boxes unaffected")
p = c.get("/admin").text
ok('name="hide_ammo" checked' in p and 'name="hide_recent" checked' in p, "switches remembered")
c.post("/admin/settings/display", data={})
ok("Ammo on hand" in c.get("/").text, "switching back shows them again")

print("Backup schedule and keep")
r = c.post("/admin/settings/backup-schedule", data={"backup_every": "weekly", "backup_days": "3", "backup_keep": "4"},
           follow_redirects=True)
p = prefs_mod.load()
ok(p.backup_every == "weekly" and p.backup_keep == 4 and backup.keep_count() == 4, "weekly, keep 4 saved")
ok("Weekly, while FIT is open" in r.text or "Weekly at" in r.text, "Admin shows the schedule")
for i in range(6):
    time.sleep(1.05)
    backup.run_backup("test")
ok(len(backup.list_backups()) == 4, f"only 4 kept ({len(backup.list_backups())})")
with SessionLocal() as db:
    def set_last(dt):
        backup._set_meta(db, "last_backup", dt.isoformat(timespec="seconds")); db.commit()
    set_last(datetime.now() - timedelta(days=3))
    ok(not backup._due_desktop(db), "weekly: not due 3 days after the last backup")
    set_last(datetime.now() - timedelta(days=7, minutes=1))
    ok(backup._due_desktop(db), "weekly: due after 7 days")
    set_last(datetime.now() - timedelta(days=5))
    ok(not backup.status(db)["stale"], "weekly: no 'no backup' warning after 5 days")
    set_last(datetime.now() - timedelta(days=10))
    ok(backup.status(db)["stale"], "weekly: warning after 10 days")
    prefs_mod.save(db, backup_every="days", backup_days=3); db.commit()
    set_last(datetime.now() - timedelta(days=2)); ok(not backup._due_desktop(db), "every 3 days: not due after 2")
    set_last(datetime.now() - timedelta(days=3, minutes=1)); ok(backup._due_desktop(db), "every 3 days: due after 3")
    prefs_mod.save(db, backup_every="monthly"); db.commit()
    ok(backup.next_date(date(2026, 1, 31)) == date(2026, 2, 28) and backup.next_date(date(2026, 12, 15)) == date(2027, 1, 15),
       "monthly: same day next month (Jan 31 → Feb 28)")
    prefs_mod.save(db, backup_every="biweekly"); db.commit()
    ok(backup.interval_days() == 14, "bi-weekly = 14 days")
    # Docker scheduler: at the backup time, on the due date
    backup._is_sqlite = lambda: False
    backup.settings.backup_time = "00:00"
    backup._set_meta(db, "last_scheduled_backup_date", (date.today() - timedelta(days=13)).isoformat()); db.commit()
    ok(not backup._due(db), "Docker bi-weekly: not due on day 13")
    backup._set_meta(db, "last_scheduled_backup_date", (date.today() - timedelta(days=14)).isoformat()); db.commit()
    ok(backup._due(db), "Docker bi-weekly: due on day 14")
    ok("at 00:00" in backup.next_backup(db), "next backup shown with the time")
    backup._is_sqlite = lambda: True
    # overdue alert follows the schedule
    st = {}
    alerts.save(db, {**alerts.defaults(), "webhook_url": "http://127.0.0.1:9/none", "overdue_hours": 2}); db.commit()
    sent = []
    alerts._send_later = lambda *a: sent.append(a)
    alerts.check_overdue(db, (datetime.now() - timedelta(days=5)).isoformat(), 14 * 24)
    ok(not sent, "no overdue alert 5 days into a bi-weekly schedule")
    alerts.check_overdue(db, (datetime.now() - timedelta(days=15)).isoformat(), 14 * 24)
    ok(sent and sent[0][0] == "overdue", "overdue alert when the bi-weekly backup is late")
    a = alerts.load(db)
    db.query(__import__("app.models", fromlist=["AppMeta"]).AppMeta).filter_by(key="alerts").one().value = \
        json.dumps({**json.loads(db.query(__import__("app.models", fromlist=["AppMeta"]).AppMeta).filter_by(key="alerts").one().value), "overdue_hours": 26})
    db.commit()
    ok(alerts.load(db)["overdue_hours"] == 2, "a 2.2 setting (26 hours) reads as '2 hours late'")
    prefs_mod.save(db, backup_every="daily", backup_keep=30); db.commit()
import importlib  # noqa: E402
importlib.reload(alerts)

print("Password recovery by email (Docker)")
ok("Forgot password?" not in TestClient(app).get("/login").text, "off by default: no link on the sign-in page")
ok(TestClient(app).get("/forgot-password", follow_redirects=False).status_code == 303, "pages unavailable while off")
c.post("/admin/settings/alerts", data={"email_to": "alerts@example.com", "smtp_host": "127.0.0.1", "smtp_port": str(PORT),
                                       "smtp_security": "none", "overdue_hours": "0", "action": "save"})
page = c.get("/admin").text
ok('id="recovery"' in page and 'value="alerts@example.com"' in page, "Admin panel; address starts as the alerts address")
r = c.post("/admin/settings/recovery", data={"enabled": "on", "email": "dave@example.com", "password": "wrong"},
           follow_redirects=True)
ok(any("current password is wrong" in x for x in flashes(r)) and not recovery.load(SessionLocal())["enabled"],
   "turning it on needs the current password")
c.post("/admin/settings/recovery", data={"enabled": "on", "email": "dave@example.com", "password": PW})
with SessionLocal() as db:
    ok(recovery.active(db) and recovery.load(db)["email"] == "dave@example.com", "turned on, codes to dave@example.com")
anon = TestClient(app, client=("198.51.100.20", 5000))
ok("Forgot password?" in anon.get("/login").text, "sign-in page shows Forgot password?")

other = TestClient(app, client=("10.0.0.9", 5000))           # another device, signed in before the reset
other.post("/login", data={"username": "dave", "password": PW, "next": "/"})
ok(other.get("/", follow_redirects=False).status_code == 200, "other device signed in")

n0 = len(mails)
r = anon.post("/forgot-password", data={"username": "nobody"}, follow_redirects=True)
msg_unknown = " ".join(flashes(r))
r = anon.post("/forgot-password", data={"username": "dave"}, follow_redirects=True)
msg_known = " ".join(flashes(r))
ok(msg_unknown == msg_known and "If that account exists" in msg_known, "same answer for unknown and real usernames")
ok(wait_mail(n0 + 1) and len(mails) == n0 + 1, "one email (only for the real account)")
mail = mails[-1]
code = re.search(r"Recovery code:\s+([A-Z0-9]{4}-[A-Z0-9]{4})", mail).group(1)
ok("To: dave@example.com" in mail and "198.51.100.20" in mail, f"code {code} sent to the recovery address, with the IP")
ok(not re.search(r"[01OIL]", code.replace("-", "")), "code avoids look-alike characters")
with SessionLocal() as db:
    raw = db.query(__import__("app.models", fromlist=["AppMeta"]).AppMeta).filter(
        __import__("app.models", fromlist=["AppMeta"]).AppMeta.key.like("pwreset:%")).one().value
ok(code not in raw and code.replace("-", "") not in raw, "only a hash of the code is stored")

r = anon.post("/reset-password", data={"username": "dave", "code": "AAAA-BBBB", "password": "new-password-123",
                                       "confirm": "new-password-123"})
ok(r.status_code == 401 and "wrong or has expired" in r.text, "wrong code refused")
ok("Wrong or expired recovery code" in c.get("/admin/failed-signins").text, "wrong code listed in Failed sign-ins")
r = anon.post("/reset-password", data={"username": "dave", "code": code.lower(), "password": "short",
                                       "confirm": "short"})
ok("at least 10" in r.text, "new password must be 10+ characters")
r = anon.post("/reset-password", data={"username": "dave", "code": code.lower().replace("-", ""),
                                       "password": "new-password-123", "confirm": "new-password-123"},
              follow_redirects=False)
ok(r.status_code == 303 and r.headers["location"] == "/login", "right code (any case, with or without the dash) resets the password")
ok(TestClient(app).post("/login", data={"username": "dave", "password": "new-password-123", "next": "/"},
                        follow_redirects=False).status_code == 303, "the new password works")
ok(TestClient(app, client=("1.2.3.4", 1)).post("/login", data={"username": "dave", "password": PW, "next": "/"},
                                              follow_redirects=False).status_code == 401, "the old one doesn't")
r = other.get("/", follow_redirects=False)
ok(r.status_code == 303 and "expired=2" in r.headers["location"], "the other device was signed out")
ok(wait_mail(n0 + 2) and "Your FIT password was changed" in mails[-1], "'password was changed' email sent")
r = anon.post("/reset-password", data={"username": "dave", "code": code, "password": "another-pass-123",
                                       "confirm": "another-pass-123"})
ok(r.status_code in (401, 429), "a code works only once")
PW = "new-password-123"

# hourly limit (3 per hour – one used above)
for _ in range(3):
    anon.post("/forgot-password", data={"username": "dave"})
time.sleep(0.5)
ok(len(mails) == n0 + 4, f"at most 3 codes an hour ({len(mails) - n0 - 2} more sent)")
with SessionLocal() as db:
    ok(db.query(AuditLog).filter(AuditLog.summary.like("%already sent this hour%")).count() >= 1, "the refused request is in the audit log")

# expiry and 5 wrong tries
with SessionLocal() as db:
    from app.models import AppMeta, User
    uid = db.query(User).filter_by(username="dave").one().id
    m = db.get(AppMeta, f"pwreset:{uid}")
    rec = json.loads(m.value); rec["sent"] = []; m.value = json.dumps(rec); db.commit()
anon2 = TestClient(app, client=("198.51.100.30", 5000))
anon2.post("/forgot-password", data={"username": "dave"}); wait_mail(n0 + 5)
code2 = re.search(r"Recovery code:\s+([A-Z0-9-]{9})", mails[-1]).group(1)
real = time.time
recovery.time.time = lambda: real() + 16 * 60
r = anon2.post("/reset-password", data={"username": "dave", "code": code2, "password": "xpired-pass-123", "confirm": "xpired-pass-123"})
ok(r.status_code == 401, "a code expires after 15 minutes")
recovery.time.time = real
with SessionLocal() as db:
    m = db.get(AppMeta, f"pwreset:{uid}"); rec = json.loads(m.value); rec["sent"] = []; m.value = json.dumps(rec); db.commit()
anon2.post("/forgot-password", data={"username": "dave"}); wait_mail(n0 + 6)
code3 = re.search(r"Recovery code:\s+([A-Z0-9-]{9})", mails[-1]).group(1)
from app.services import signin_guard  # noqa: E402
with SessionLocal() as db:
    signin_guard.clear(db); db.commit()      # earlier wrong codes in this test already count toward the lockout
for i in range(5):
    TestClient(app, client=(f"192.0.2.{100 + i}", 5000)).post("/reset-password", data={
        "username": "dave", "code": "ZZZZ-ZZZZ", "password": "xxxxxxxxxx", "confirm": "xxxxxxxxxx"})
from app.services import signin_guard  # noqa: E402
with SessionLocal() as db:
    signin_guard.clear(db); db.commit()
r = TestClient(app, client=("192.0.2.200", 5000)).post("/reset-password", data={
    "username": "dave", "code": code3, "password": "xxxxxxxxxx", "confirm": "xxxxxxxxxx"})
ok(r.status_code == 401, "5 wrong tries cancel the code")

print("Change password signs out other sessions")
me, other2 = TestClient(app, client=("10.1.1.1", 1)), TestClient(app, client=("10.1.1.2", 1))
for cl in (me, other2):
    cl.post("/login", data={"username": "dave", "password": PW, "next": "/"})
n = len(mails)
r = me.post("/account", data={"current": PW, "password": "changed-pass-999", "confirm": "changed-pass-999"},
            follow_redirects=True)
ok("other signed-in sessions were signed out" in " ".join(flashes(r)), "Change password says so")
ok(me.get("/", follow_redirects=False).status_code == 200, "this session stays signed in")
ok(other2.get("/", follow_redirects=False).status_code == 303, "other sessions are signed out")
ok(wait_mail(n + 1) and "changed in Change password" in mails[-1], "'password was changed' email sent")

ctl.stop()
print("\nRESULT:", "FAILED – " + "; ".join(fails) if fails else "PASSED")
sys.exit(1 if fails else 0)

"""2.5: password recovery by email on every edition, shown in Admin only while sign-in is on;
"Created by" in Admin → About.
Run:  python tests/release_250_test.py docker|windows|mac    (fresh SQLite database; needs aiosmtpd)"""
import logging
import os
import re
import socket
import sys
import tempfile
import time

edition = sys.argv[1] if len(sys.argv) > 1 else "docker"
desktop = edition != "docker"
tmp = tempfile.mkdtemp(prefix="fit-250-")
os.environ.update({
    "DATABASE_URL": f"sqlite:///{tmp}/fit.db", "FIT_EDITION": edition,
    "FIT_SESSION_SECRET": "s" * 40, "FIT_ENCRYPTION_KEY": "k" * 40,
    "FIT_DATA_DIR": f"{tmp}/data", "FIT_BACKUP_DIR": f"{tmp}/bk", "FIT_BACKUPS_ENABLED": "false",
    "FIT_BACKUP_PASSWORD": "backup-pw-123", "FIT_SECURE_COOKIES": "false",
})
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
logging.basicConfig(level=logging.INFO, format="    log %(name)s: %(message)s")   # shows mail errors
for noisy in ("alembic", "mail.log", "httpx"):
    logging.getLogger(noisy).setLevel(logging.WARNING)
from aiosmtpd.controller import Controller  # noqa: E402
from csrf_client import TestClient  # noqa: E402

from app.db import SessionLocal, init_database  # noqa: E402
init_database()
from app.main import app  # noqa: E402
from app.services import recovery  # noqa: E402

PW, NEW = "correct-horse", "new-password-123"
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


print(f"Edition: {edition}")
c = TestClient(app, base_url="http://testserver")
data = {"signin_switch": "1"}                       # set up with sign-in OFF
if not desktop:
    data.update(username="dave", password=PW, confirm=PW)
c.post("/setup", data=data)

admin = c.get("/admin").text
ok("<dt>Created by</dt><dd>DarkShadow-1 &amp; Claude</dd>" in admin, "About: Created by DarkShadow-1 & Claude")
ok(admin.index("<dt>Version</dt>") < admin.index("<dt>Created by</dt>") < admin.index("<dt>Database schema</dt>"),
   "Created by sits right under Version")
ok('id="recovery"' not in admin, "sign-in off: no Password recovery section")
r = c.post("/admin/settings/recovery", data={"enabled": "on", "email": "dave@example.com", "password": PW},
           follow_redirects=True)
ok(any("only used while sign-in is on" in f for f in flashes(r)), "recovery can't be changed while sign-in is off")

# --- sign-in on
if desktop:
    c.post("/admin/settings/signin-on", data={"username": "dave", "password": PW, "confirm": PW})
else:
    c.post("/admin/settings/signin-on", data={"username": "dave", "password": PW})
admin = c.get("/admin").text
ok('id="recovery"' in admin, "sign-in on: Password recovery section shown")
ok(("Set this up before you need it" in admin) == desktop, "desktop: 'set it up before you need it' note")
ok(("entrypoint.sh set-password" in admin[admin.index('id="recovery"'):]) != desktop, "Docker: set-password command note")

c.post("/admin/settings/alerts", data={"email_to": "alerts@example.com", "smtp_host": "127.0.0.1",
                                       "smtp_port": str(PORT), "smtp_security": "none", "overdue_hours": "0",
                                       "action": "save"})
r = c.post("/admin/settings/recovery", data={"enabled": "on", "email": "dave@example.com", "password": PW},
           follow_redirects=True)
ok(any("codes go to dave@example.com" in f for f in flashes(r)), "recovery turned on")
with SessionLocal() as db:
    ok(recovery.active(db), "recovery active")

anon = TestClient(app, base_url="http://testserver")
ok("Forgot password?" in anon.get("/login").text, "sign-in page shows Forgot password?")
n0 = len(mails)
t0 = time.time()
anon.post("/forgot-password", data={"username": "dave"})
ok(wait_mail(n0 + 1), f"code emailed ({time.time() - t0:.1f}s)")
if len(mails) <= n0:
    from app.services import alerts
    with SessionLocal() as db:
        cfg = alerts.load(db)
        print("    debug: recovery active", recovery.active(db), "| smtp", cfg.get("smtp_host"), cfg.get("smtp_port"),
              cfg.get("smtp_security"), "| socket.getfqdn() took", end=" ")
    t = time.time(); socket.getfqdn(); print(f"{time.time() - t:.1f}s")
    try:
        alerts._email({**cfg, "email_to": "dave@example.com"}, "debug", "debug")
        print("    debug: direct send worked")
    except Exception as exc:  # noqa: BLE001
        print("    debug: direct send failed:", repr(exc))
    sys.exit(1)
mail = mails[-1]
code = re.search(r"Recovery code:\s+([A-Z0-9]{4}-[A-Z0-9]{4})", mail).group(1)
where = "in the FIT app on the " + {"mac": "Mac", "linux": "Linux computer"}.get(edition, "PC")
ok((where in mail) == desktop and ("IP address" in mail) != desktop,
   "the email says where it was asked from" + (f" ({where})" if desktop else " (IP address)"))
r = anon.post("/reset-password", data={"username": "dave", "code": "AAAA-BBBB", "password": NEW, "confirm": NEW})
ok(r.status_code == 401, "wrong code refused")
r = anon.post("/reset-password", data={"username": "dave", "code": code, "password": NEW, "confirm": NEW},
              follow_redirects=False)
ok(r.status_code == 303 and r.headers["location"] == "/login", "right code resets the password")
ok(TestClient(app).post("/login", data={"username": "dave", "password": NEW, "next": "/"},
                        follow_redirects=False).status_code == 303, "the new password works")
ok(wait_mail(n0 + 2) and "Your FIT password was changed" in mails[-1], "'password was changed' email sent")
ok(("entrypoint.sh" in mails[-1]) != desktop, "the 'changed' email gives the right advice for the edition")

# --- sign-in off again: hidden and unusable; settings kept
c = TestClient(app, base_url="http://testserver")
c.post("/login", data={"username": "dave", "password": NEW, "next": "/"})
r = c.post("/admin/settings/signin-off", data={"password": NEW}, follow_redirects=True)
admin = c.get("/admin").text
ok('id="recovery"' not in admin and "Turn sign-in on" in admin, "sign-in off again: section hidden")
with SessionLocal() as db:
    ok(not recovery.active(db) and recovery.load(db)["enabled"], "recovery inactive, but its settings are kept")
ok(TestClient(app).get("/forgot-password", follow_redirects=False).status_code in (302, 303, 307),
   "Forgot password pages unavailable while sign-in is off")
if desktop:
    c.post("/admin/settings/signin-on", data={"username": "dave", "password": NEW})
else:
    c.post("/admin/settings/signin-on", data={"username": "dave", "password": NEW})
admin = c.get("/admin").text
ok('id="recovery"' in admin and 'value="dave@example.com"' in admin, "sign-in on again: section back, address kept")

help_page = c.get("/help").text
ok('id="password-recovery"' in help_page, "Help has the Forgotten password topic")
ok("Created by" not in help_page or "DarkShadow-1 &amp; Claude" in help_page, "Help names the creators")

ctl.stop()
print("\nALL PASSED" if not fails else f"\n{len(fails)} FAILED")
sys.exit(1 if fails else 0)

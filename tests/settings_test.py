"""Sign-in switch, password guard, idle and dashboard settings.
Run:  python tests/settings_test.py docker|windows     (uses a fresh SQLite database in a temp folder)"""
import os
import re
import sys
import tempfile

edition = sys.argv[1] if len(sys.argv) > 1 else "docker"
tmp = tempfile.mkdtemp(prefix="fit-settings-")
os.environ.update({
    "DATABASE_URL": f"sqlite:///{tmp}/fit.db", "FIT_EDITION": edition,
    "FIT_SESSION_SECRET": "s" * 40, "FIT_ENCRYPTION_KEY": "k" * 40,
    "FIT_DATA_DIR": f"{tmp}/data", "FIT_BACKUP_DIR": f"{tmp}/bk", "FIT_BACKUPS_ENABLED": "false",
    "FIT_BACKUP_PASSWORD": "backup-pw-123", "FIT_SECURE_COOKIES": "false",
})
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from csrf_client import TestClient  # noqa: E402

from app.db import init_database  # noqa: E402
init_database()
from app.main import app  # noqa: E402

PW = "correct-horse"
desktop = edition != "docker"
fails = []


def ok(cond, msg):
    print(("  PASS " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)


def flashes(r):
    return re.findall(r'class="flash[^"]*">(.*?)</div>', r.text, re.S)


with TestClient(app, base_url="http://testserver") as c:
    r = c.get("/")
    ok(r.url.path == "/setup", f"fresh install goes to setup ({r.url.path})")
    ok("Require sign-in" in r.text, "setup shows the Require sign-in switch")

    # --- set up with sign-in OFF
    data = {"signin_switch": "1"}
    if not desktop:
        data.update(username="dave", password=PW, confirm=PW)
    r = c.post("/setup", data=data)
    ok(r.url.path == "/" and "Dashboard" in r.text, "setup with sign-in off opens the dashboard")
    ok("Sign out" not in r.text, "Sign out is hidden while sign-in is off")
    ok(c.get("/login").url.path == "/", "/login goes straight to the dashboard")
    if not desktop:
        bad = c.post("/setup", data={"username": "x", "password": "y" * 12, "confirm": "y" * 12})
        ok(bad.url.path in ("/", "/login"), "setup can't be run twice")

    tb = c.post("/lists/ammo-brands/quick-add", data={"name": "TestBrand"}).json()["id"]
    c.post("/ammo", data={"brand_id": tb, "quantity": "50"})
    audit = c.get("/admin/audit").text
    ok("(no sign-in)" in audit, "audit log marks entries '(no sign-in)'")

    admin = c.get("/admin").text
    ok("Turn sign-in on" in admin, "Admin shows 'Turn sign-in on'")
    ok(("Change password" in admin) != desktop, "Change password only when there is a login")
    ok(("Anyone on your network" in admin) != desktop, "Docker shows the network warning")

    # --- password guard on Reset (Docker only)
    reset_page = c.get("/admin/reset").text
    ok(("guard_password" in reset_page) != desktop, "Reset asks for the password only on Docker")
    if not desktop:
        r = c.post("/admin/reset", data={"confirm": "RESET", "skip_backup": "on", "guard_password": "wrong-pass"})
        ok(any("Wrong password" in f for f in flashes(r)), "Reset refused with the wrong password")
        ok("TestBrand" in c.get("/ammo").text, "data still there after refused reset")
        r = c.post("/admin/reset", data={"confirm": "RESET", "skip_backup": "on", "guard_password": PW})
        ok("TestBrand" not in c.get("/ammo").text, "Reset works with the right password")
    else:
        r = c.post("/admin/reset", data={"confirm": "RESET", "skip_backup": "on"})
        ok("TestBrand" not in c.get("/ammo").text, "desktop Reset works without a password")

    # --- turn sign-in ON
    if desktop:
        r = c.post("/admin/settings/signin-on", data={"username": "dave", "password": "short", "confirm": "short"})
        ok(any("10 characters" in f for f in flashes(r)), "creating a login checks the password length")
        r = c.post("/admin/settings/signin-on", data={"username": "dave", "password": PW, "confirm": PW})
    else:
        r = c.post("/admin/settings/signin-on", data={"username": "dave", "password": "nope-nope-nope"})
        ok(any("Wrong username" in f for f in flashes(r)), "turning sign-in on refuses a wrong password")
        r = c.post("/admin/settings/signin-on", data={"username": "dave", "password": PW})
    ok(any("Sign-in is on" in f for f in flashes(r)), "sign-in turned on")
    ok("Sign out" in c.get("/").text, "Sign out is back")

with TestClient(app, base_url="http://testserver") as c2:
    ok(c2.get("/").url.path == "/login", "a new visitor now has to sign in")
    r = c2.post("/login", data={"username": "dave", "password": PW, "next": "/"})
    ok(r.url.path == "/", "sign in works")

    # --- idle setting
    c2.post("/admin/settings/idle", data={"idle_minutes": "0"})
    from app import prefs
    ok(prefs.load().idle_minutes == 0, "idle sign-out can be turned off")
    c2.post("/admin/settings/idle", data={"idle_minutes": "120"})
    ok(prefs.load().idle_minutes == 120, "idle sign-out set to 2 hours")
    ok('value="120" selected' in c2.get("/admin").text, "Admin shows the chosen idle time")

    # --- dashboard hiding
    d = c2.get("/").text
    ok("Cost of active firearms" in d and "<h3>Sold</h3>" in d, "dashboard shows cost and sold by default")
    c2.post("/admin/settings/display", data={"hide_costs": "on", "hide_sold": "on"})
    d = c2.get("/").text
    ok("Cost of active firearms" not in d and "<h3>Sold</h3>" not in d, "cost and sold boxes hidden")
    ok('class="grid g1"' in d and "<h3>Backups</h3>" in d, "Backups fills the row")
    c2.post("/admin/settings/display", data={"hide_sold": "on"})
    d = c2.get("/").text
    ok("Cost of active firearms" in d and 'class="grid g2"' in d, "only sold hidden -> 2 boxes")

    # --- turn sign-in OFF again
    r = c2.post("/admin/settings/signin-off", data={"password": "wrong-wrong-wrong"})
    ok(any("Wrong password" in f for f in flashes(r)), "turning sign-in off needs the right password")
    r = c2.post("/admin/settings/signin-off", data={"password": PW})
    ok(any("Sign-in is off" in f for f in flashes(r)), "sign-in turned off")

with TestClient(app, base_url="http://testserver") as c3:
    ok(c3.get("/").url.path == "/", "a new visitor opens FIT without signing in")
    help_ = c3.get("/help").text
    ok('id="settings"' in help_, "Help has the Settings topic")

print("\nRESULT:", "FAILED – " + "; ".join(fails) if fails else "PASSED")
sys.exit(1 if fails else 0)

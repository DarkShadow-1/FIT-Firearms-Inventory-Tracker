"""4.0: the update check (GitHub Releases), the end of the PostgreSQL mode, and the large-collection
paging. Uses a local file instead of GitHub (FIT_UPDATE_URL), so it needs no internet.
Run:  python tests/release_400_test.py        (fresh SQLite database)"""
import json
import os
import re
import subprocess
import sys
import tempfile

tmp = tempfile.mkdtemp(prefix="fit-400-")
release = {
    "tag_name": "v9.8.7", "html_url": "https://github.com/DarkShadow-1/FIT-Firearms-Inventory-Tracker/releases/tag/v9.8.7",
    "published_at": "2027-03-01T12:00:00Z",
    "body": "## What's new\n\n- **Faster** lists\n- A `code` word and <script>alert(1)</script>\n\n| File | For |\n|---|---|\n| a | b |\n",
    "assets": [{"name": n, "browser_download_url": "https://github.com/x/releases/download/v9.8.7/" + n, "size": 1048576 * 3}
               for n in ("FIT-Setup-9.8.7.exe", "FIT-Setup-9.8.7-arm64.exe", "FIT-9.8.7-mac-arm64.dmg",
                         "FIT-9.8.7-mac-intel.dmg", "FIT-9.8.7-linux-x64.AppImage", "FIT-9.8.7-linux-arm64.AppImage",
                         "FIT-9.8.7-android.apk")],
}
# a local "GitHub" for the downloads (Install now)
import hashlib, http.server, threading  # noqa: E402,E401
dl_dir = os.path.join(tmp, "dl"); os.makedirs(dl_dir)
for a in release["assets"]:
    data = ("fake " + a["name"]).encode() * 5000
    open(os.path.join(dl_dir, a["name"]), "wb").write(data)
    a["digest"] = "sha256:" + hashlib.sha256(data).hexdigest()
    a["size"] = len(data)


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=dl_dir, **k)

    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Quiet)
threading.Thread(target=srv.serve_forever, daemon=True).start()
PREFIX = f"http://127.0.0.1:{srv.server_address[1]}/"
for a in release["assets"]:
    a["browser_download_url"] = PREFIX + a["name"]
os.environ["FIT_UPDATE_DOWNLOAD_PREFIX"] = PREFIX
os.environ["FIT_BACKUP_PASSWORD"] = "update-test-backup-password"
rel_file = os.path.join(tmp, "latest.json")
with open(rel_file, "w") as f:
    json.dump(release, f)
os.environ.update({"DATABASE_URL": f"sqlite:///{tmp}/fit.db", "FIT_EDITION": "windows",
                   "FIT_SESSION_SECRET": "s" * 40, "FIT_ENCRYPTION_KEY": "k" * 40,
                   "FIT_DATA_DIR": f"{tmp}/data", "FIT_BACKUP_DIR": f"{tmp}/bk", "FIT_BACKUPS_ENABLED": "false",
                   "FIT_SECURE_COOKIES": "false", "FIT_UPDATE_URL": __import__("pathlib").Path(rel_file).as_uri(), "FIT_UPDATE_DELAY": "3600"})
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
from csrf_client import TestClient  # noqa: E402

from app.db import SessionLocal, init_database  # noqa: E402
init_database()
from app.main import app  # noqa: E402
from app.services import updates  # noqa: E402

fails = []


def ok(cond, msg):
    print(("  PASS " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)


# ---- versions and downloads -------------------------------------------------------------------
ok(updates.newer("4.0.1", "4.0.0") and updates.newer("v4.1.0", "4.0.9") and not updates.newer("4.0.0", "4.0.0")
   and not updates.newer("3.9.9", "4.0.0") and updates.newer("10.0.0", "9.9.9"), "version comparison")
A = [{"name": a["name"], "url": a["browser_download_url"]} for a in release["assets"]]
for ed, mach, want in (("windows", "AMD64", "FIT-Setup-9.8.7.exe"), ("windows", "ARM64", "FIT-Setup-9.8.7-arm64.exe"),
                       ("mac", "arm64", "FIT-9.8.7-mac-arm64.dmg"), ("mac", "x86_64", "FIT-9.8.7-mac-intel.dmg"),
                       ("linux", "x86_64", "FIT-9.8.7-linux-x64.AppImage"), ("linux", "aarch64", "FIT-9.8.7-linux-arm64.AppImage"),
                       ("android", "aarch64", "FIT-9.8.7-android.apk"), ("docker", "x86_64", None)):
    got = updates.pick_asset(A, ed, mach).get("name")
    ok(got == want, f"download for {ed} on {mach}: {got}")

# ---- the release notes are shown safely -------------------------------------------------------
h = updates.notes_html(release["body"])
ok("<strong>Faster</strong>" in h and "<code>code</code>" in h and "<li>" in h and "<h4>" in h, "release notes: Markdown shown")
ok("<script>" not in h and "&lt;script&gt;" in h, "release notes: HTML from GitHub is escaped")

# ---- Admin and the dashboard ------------------------------------------------------------------
c = TestClient(app, base_url="http://testserver")
c.post("/setup", data={"signin_switch": "1", "username": "dave", "password": "correct-horse", "confirm": "correct-horse"})
r = c.get("/admin")
ok('id="updates"' in r.text and "Not checked yet" in r.text, "Admin: Updates panel, not checked yet")
r = c.post("/admin/updates/check", follow_redirects=True)
ok("FIT 9.8.7 is available" in r.text, "Check now: the new version is shown")
ok("FIT-Setup-9.8.7.exe" in r.text or "FIT-Setup-9.8.7-arm64.exe" in r.text, "Windows app: the right download is offered")
ok("data-external" in r.text and "What's new in 9.8.7" in r.text and "<strong>Faster</strong>" in r.text,
   "the changelog is shown with the download")
r = c.get("/")
ok('id="update-note"' in r.text and "FIT 9.8.7 is available" in r.text, "dashboard: a note about the new version")
c.post("/admin/settings/updates", data={})
r = c.get("/")
ok('id="update-note"' not in r.text, "turned off: no note on the dashboard")
ok("The update check is off" in c.get("/admin").text, "turned off: Admin says so")
c.post("/admin/settings/updates", data={"update_check": "on"})
ok('id="update-note"' in c.get("/").text, "turned on again: the note is back")

# ---- Install now ------------------------------------------------------------------------------
import time  # noqa: E402
from app.services import updater  # noqa: E402
ok("Install FIT 9.8.7 now" not in c.get("/admin").text, "not a packaged app: no Install now button (Download instead)")
real_can = updater.can_install
updater.can_install = lambda a: bool(a) and bool(updater._digest(a)) and a["url"].startswith(PREFIX)
got = []
updater.INSTALLERS["windows"] = lambda path: got.append(path)
r = c.get("/admin")
ok("Install FIT 9.8.7 now" in r.text and "Download only" in r.text, "packaged app: Install now and Download only")


def wait_update(timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        st = updater.state()
        if st["status"] in ("installing", "error", "done") and (got or st["status"] != "installing"):
            return st
        time.sleep(0.2)
    return updater.state()


r = c.post("/admin/updates/install", follow_redirects=True)
ok("Updating to FIT 9.8.7" in r.text and 'id="update-progress"' in r.text, "Install now opens the progress page")
st = wait_update()
ok(st["status"] == "installing" and got and got[0].name == "FIT-Setup-9.8.7.exe", f"downloaded, checked, handed to the installer ({st['status']}: {st['message']})")
ok(got and got[0].read_bytes() == open(os.path.join(dl_dir, "FIT-Setup-9.8.7.exe"), "rb").read(), "the installer file is exactly the published one")
ok(c.get("/admin/updates/progress").json()["status"] == "installing", "the progress page can follow it")
bk = os.listdir(os.path.join(tmp, "bk")) if os.path.isdir(os.path.join(tmp, "bk")) else []
ok(any(b.startswith("fit-backup-") for b in bk), "a backup was made first")
with SessionLocal() as db:
    from app.models import AuditLog
    ok(db.query(AuditLog).filter(AuditLog.summary.like("Installing FIT 9.8.7%")).count() == 1, "the update is in the audit log")

# a file that doesn't match GitHub's fingerprint is refused and deleted
got.clear()
open(os.path.join(dl_dir, "FIT-Setup-9.8.7.exe"), "ab").write(b"tampered")
updater._state["status"] = "idle"
c.post("/admin/updates/install")
st = wait_update()
ok(st["status"] == "error" and "SHA-256" in st["message"] and not got, "tampered download: refused, nothing installed")
ok(not os.path.exists(os.path.join(tmp, "data", "updates", "FIT-Setup-9.8.7.exe.part")), "… and the bad file was deleted")
updater.can_install = real_can
ok(not updater.can_install({"url": "https://example.com/FIT-Setup-9.8.7.exe", "digest": "sha256:00"}),
   "only files from FIT's Releases page are installed")

# Linux: the helper waits for FIT to close, starts the new AppImage and removes the old one
if sys.platform.startswith("linux"):
    lt = os.path.join(tmp, "lin"); os.makedirs(lt)
    old_ai, new_ai, mark = os.path.join(lt, "FIT-1.0.0-linux-x64.AppImage"), os.path.join(lt, "FIT-9.8.7-linux-x64.AppImage"), os.path.join(lt, "started")
    open(old_ai, "w").write("#!/bin/sh\n")
    open(new_ai, "w").write(f"#!/bin/sh\necho ok > {mark}\n")
    sleeper = subprocess.Popen(["sleep", "1.5"])
    sh = os.path.join(lt, "h.sh")
    open(sh, "w").write(updater.linux_script(__import__("pathlib").Path(new_ai), __import__("pathlib").Path(old_ai), sleeper.pid))
    subprocess.Popen(["/bin/sh", sh]); sleeper.wait(); time.sleep(2)
    ok(os.path.exists(mark) and not os.path.exists(old_ai), "Linux: new AppImage started after FIT closed, old one removed")
    p = subprocess.run(["sh", "-n", "/dev/stdin"], input=updater.mac_script(__import__("pathlib").Path("/tmp/x.dmg"),
                       __import__("pathlib").Path("/Applications/FIT.app"), 1), text=True, capture_output=True)
    ok(p.returncode == 0, "Mac: the helper script is valid shell")

with SessionLocal() as db:            # this version is the newest one: no note
    release["tag_name"] = "v" + updates.__version__
    with open(rel_file, "w") as f:
        json.dump(release, f)
    updates.check_now(db)
ok('id="update-note"' not in c.get("/").text and "You have the latest version" in c.get("/admin").text,
   "up to date: no note, Admin says it's the latest")
updates.API_URL = __import__("pathlib").Path(tmp, "missing.json").as_uri()
r = c.post("/admin/updates/check", follow_redirects=True)
ok(("Couldn't reach GitHub" in r.text or "Couldn&#39;t reach GitHub" in r.text) and "Last check failed" in r.text, "offline: a clear message, nothing breaks")

# ---- the FIT Instructions Guide ----------------------------------------------------------------
guide = os.path.join(ROOT, "docs", "FIT Instructions Guide.pdf")
app_copy = os.path.join(ROOT, "app", "assets", "FIT Instructions Guide.pdf")
ok(open(guide, "rb").read() == open(app_copy, "rb").read(), "the guide in docs/ and inside the app are the same file")
r = c.get("/help/guide.pdf?dl=1")
ok(r.status_code == 200 and r.content.startswith(b"%PDF") and "FIT%20Instructions%20Guide.pdf" in r.headers.get("content-disposition", ""),
   "Help serves the guide as 'FIT Instructions Guide.pdf'")
ok('data-url="/help/guide.pdf"' in c.get("/help").text, "Help has the Download the FIT Instructions Guide button")
try:
    from pypdf import PdfReader
    pdf = PdfReader(guide)
    first = pdf.pages[0].extract_text()
    toc_text = pdf.pages[1].extract_text() + pdf.pages[2].extract_text()
    ok(f"FIT {updates.__version__}" in first, f"the guide is for this version ({updates.__version__}) – else run docs/guide/build.py")
    ok("Glossary" in toc_text and "Troubleshooting" in toc_text and re.search(r"Installation\D+\d+", toc_text),
       "the guide's contents list chapters with page numbers")
    ok(len(pdf.pages) >= 20, f"the guide has {len(pdf.pages)} pages")
except ImportError:
    print("  (pypdf not installed – guide text not checked)")
ok("Already keep your inventory in a spreadsheet?" in c.get("/import").text, "Import explains the example spreadsheet")
h = c.get("/help").text
ok('id="backup-vs-transfer"' in h and 'id="updates"' in h, "Help: backup vs transfer, updates")

# ---- a FIT 2.x (PostgreSQL) setup is refused with a clear message -----------------------------
env = {k: v for k, v in os.environ.items() if k not in ("DATABASE_URL", "FIT_DB_KEY")}
env.update(FIT_EDITION="docker", DATABASE_URL="postgresql+psycopg://fit:pw@fit-db:5432/fit", FIT_DATA_DIR=tmp + "/pg")
p = subprocess.run([sys.executable, "-m", "app.cli", "prepare-db"], env=env, cwd=ROOT, capture_output=True, text=True)
ok(p.returncode == 2 and "Upgrade to FIT 3.3.0 first" in p.stderr, "FIT 2.x setup: prepare-db stops and explains the upgrade path")
env.pop("DATABASE_URL")
p = subprocess.run([sys.executable, "-m", "app.cli", "prepare-db"], env=env, cwd=ROOT, capture_output=True, text=True)
ok(p.returncode == 2 and "FIT_DB_KEY is missing" in p.stderr, "Docker without FIT_DB_KEY: stops with a clear message")
ok(not os.path.exists(tmp + "/pg/fit.db"), "… and no empty database is made")

print("ALL PASSED" if not fails else f"FAILED: {fails}")
sys.exit(1 if fails else 0)

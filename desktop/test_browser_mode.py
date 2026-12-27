"""Browser mode (the Linux app; `--browser` on Windows/Mac): only the tab FIT opened can use it.
Run:  python desktop/test_browser_mode.py [command to start FIT …]
      (default: this checkout's desktop/fit_desktop.py with this Python)
Uses a stand-in "browser" that records the address FIT opens, then checks the one-time link,
the refusal of other browsers, a second start (new tab), Quit, and the Linux app's wording."""
import http.cookiejar
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
cmd = sys.argv[1:] or [sys.executable, str(HERE / "fit_desktop.py")]
tmp = Path(tempfile.mkdtemp(prefix="fit-browser-"))
opened = tmp / "opened.txt"
# a stand-in browser (Python, so the address arrives whole – cmd.exe would cut it at "=")
fake = tmp / "browser.py"
fake.write_text(f"import sys\nopen({str(opened)!r}, 'a').write(sys.argv[1] + '\\n')\n")
browser = f'"{Path(sys.executable).as_posix()}" "{fake.as_posix()}" %s'
env = {**os.environ, "FIT_DESKTOP_HOME": str(tmp / "home"), "BROWSER": browser, "FIT_NO_MENU_ENTRY": "1"}
if "--browser" not in cmd and sys.platform != "linux" and not sys.platform.startswith("linux"):
    cmd = [*cmd, "--browser"]
fails = []


def ok(cond, msg):
    print(("  PASS " if cond else "  FAIL ") + msg, flush=True)
    if not cond:
        fails.append(msg)


def links():
    return opened.read_text().split() if opened.exists() else []


def client():
    cj = http.cookiejar.CookieJar()
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj)), cj


def get(op, url, data=None):
    try:
        r = op.open(urllib.request.Request(url, data=data), timeout=30)
        return r.status, r.read().decode("utf-8", "replace"), r.geturl()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace"), url


print("Starting:", " ".join(cmd))
proc = subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
for _ in range(240):
    if links() or proc.poll() is not None:
        break
    time.sleep(0.5)
ok(bool(links()), "FIT opened the browser with a link")
if not links():
    print((proc.stdout.read() if proc.poll() is not None else b"").decode(errors="replace")[-3000:])
    log = tmp / "home" / "fit.log"
    print(log.read_text()[-3000:] if log.exists() else "(no fit.log)")
    proc.kill()
    sys.exit(1)
link = links()[0]
base = link.split("/desktop")[0]
ok(re.fullmatch(r"http://127\.0\.0\.1:\d+/desktop/open\?t=[\w-]{20,}", link) is not None, f"one-time link ({link[:45]}…)")

stranger, _ = client()
st, body, _ = get(stranger, base + "/")
ok(st == 403 and "Open FIT from its menu entry" in body, "another browser is refused")
ok(get(stranger, base + "/login")[0] == 403, "…even on the sign-in page")
me, cj = client()
st, body, url = get(me, link)
ok(st == 200 and url.endswith("/setup"), "the link lets FIT's tab in")
ok(any(c.name == "fit_desktop" for c in cj), "fit_desktop cookie set")
ok("Link already used" in get(stranger, link)[1], "the link works only once")
ok(get(stranger, base + "/desktop/new-link")[0] in (403, 404), "new links only for FIT itself")

n = len(links())
r = subprocess.run(cmd, env=env, capture_output=True, timeout=120)
ok(r.returncode == 0 and len(links()) == n + 1, "starting FIT again opens a new tab (new one-time link)")
ok(get(client()[0], links()[-1])[0] == 200, "…and that link works")

st, body, _ = get(me, base + "/setup")
tok = re.search(r'name="csrf_token" value="([^"]+)"', body).group(1)
st, body, _ = get(me, base + "/setup", f"csrf_token={tok}&signin_switch=1".encode())
ok(st == 200 and "Dashboard" in body, "setup")
ok('action="/desktop/quit"' in body, "Quit on the menu bar")
admin = get(me, base + "/admin")[1]
ok("Keys kept in" in admin and "<dt>Created by</dt>" in admin, "Admin → About")
if sys.platform.startswith("linux"):
    ok("Linux app" in admin, "About says Linux app")
    ok("Linux app notes" in get(me, base + "/help")[1], "Help: Linux app notes")
page = get(me, base + "/help")[1]
tok = re.search(r'action="/desktop/quit"><input type="hidden" name="csrf_token" value="([^"]+)"', page).group(1)
st, body, _ = get(me, base + "/desktop/quit", f"csrf_token={tok}".encode())
ok(st == 200 and "FIT has closed" in body, "Quit: 'FIT has closed'")
try:
    proc.wait(timeout=30)
except subprocess.TimeoutExpired:
    proc.kill()
ok(proc.returncode == 0, f"FIT ended (exit code {proc.returncode})")
ok(not (tmp / "home" / "running.json").exists(), "running.json removed")
print("\nBROWSER MODE TEST PASSED" if not fails else f"\n{len(fails)} FAILED")
sys.exit(1 if fails else 0)

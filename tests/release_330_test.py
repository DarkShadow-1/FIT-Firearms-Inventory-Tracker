"""3.3: phone-sized screens. In a real browser (Chrome) at a phone's width (390 points), every main page
fits the screen (nothing to scroll sideways), the ☰ Menu button opens and closes the menu, and the firearms
list shows cards. At a tablet's width (924) the normal menu bar shows and there is no Menu button.
Run:  python tests/release_330_test.py        (needs playwright and Google Chrome or Chromium)"""
import os, secrets, shutil, subprocess, sys, tempfile, time, urllib.request
from playwright.sync_api import sync_playwright

T = tempfile.mkdtemp()
env = {**os.environ, "FIT_EDITION": "docker", "FIT_DB_KEY": secrets.token_hex(32), "FIT_BACKUP_PASSWORD": "phone-test-password",
       "FIT_SESSION_SECRET": "s" * 40, "FIT_ENCRYPTION_KEY": "k" * 40, "FIT_DATA_DIR": T + "/d", "FIT_BACKUP_DIR": T + "/b",
       "FIT_BACKUPS_ENABLED": "false", "FIT_SECURE_COOKIES": "false"}
env.pop("DATABASE_URL", None)
py = sys.executable
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
subprocess.run([py, "-m", "app.cli", "prepare-db"], env=env, check=True, capture_output=True)
srv = subprocess.Popen([py, "-m", "uvicorn", "app.main:app", "--port", "8766"], env=env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
for _ in range(60):
    try:
        urllib.request.urlopen("http://127.0.0.1:8766/healthz"); break
    except Exception:
        time.sleep(0.5)
base = "http://127.0.0.1:8766"
fails = []


def ok(c, m):
    print(("  PASS " if c else "  FAIL ") + m, flush=True)
    c or fails.append(m)


WIDE = """() => { const W = innerWidth; const r = [];
  document.querySelectorAll('main *').forEach(e => { const b = e.getBoundingClientRect();
    if (b.width && b.right > W + 1 && !e.closest('.tablewrap')) r.push(e.tagName + '.' + (e.className || '')); });
  return {page: document.documentElement.scrollWidth, W, wide: r.slice(0, 3)}; }"""
VISIBLE = "s => { const e = document.querySelector(s); return !!e && getComputedStyle(e).display !== 'none'; }"
try:
    with sync_playwright() as p:
        chrome = os.environ.get("FIT_TEST_CHROME") or next((c for c in (shutil.which("google-chrome"), shutil.which("chromium"),
                    shutil.which("chromium-browser")) if c), None)
        b = p.chromium.launch(executable_path=chrome) if chrome else p.chromium.launch()
        page = b.new_page(viewport={"width": 390, "height": 844})
        page.goto(base + "/setup")
        page.fill("input[name=username]", "dave"); page.fill("input[name=password]", "correct-horse-1")
        page.fill("input[name=confirm]", "correct-horse-1")
        page.click("button[type=submit]"); page.wait_for_load_state()
        page.goto(base + "/login")
        if page.locator("input[name=username]").count():
            page.fill("input[name=username]", "dave"); page.fill("input[name=password]", "correct-horse-1")
            page.click("button[type=submit]"); page.wait_for_load_state()
        # example data
        page.goto(base + "/import")
        page.set_input_files("input[type=file]", "app/assets/FIT Example Spreadsheet.xlsx")
        with page.expect_navigation():
            page.locator("input[type=file]").evaluate("e => e.form.requestSubmit()")
        page.wait_for_load_state()
        btn = page.locator("form button[type=submit]:has-text('Import')")
        if btn.count():
            with page.expect_navigation():
                btn.first.click()
            page.wait_for_load_state()

        # --- phone width ---
        page.goto(base + "/")
        ok(page.evaluate(VISIBLE, "header.top .menu-toggle"), "phone: the ☰ Menu button shows")
        ok(not page.evaluate(VISIBLE, "header.top nav"), "phone: the menu is closed to start")
        page.click("header.top .menu-toggle")
        ok(page.evaluate(VISIBLE, "header.top nav") and page.evaluate(VISIBLE, "header.top .tools"),
           "phone: Menu opens the menu and the tools (search, light/dark, Sign out)")
        ok(page.get_attribute("header.top .menu-toggle", "aria-expanded") == "true", "phone: Menu says it is open")
        page.click("header.top nav a[href='/firearms']"); page.wait_for_load_state()
        ok(page.url.endswith("/firearms"), "phone: a menu link opens its page")
        ok(not page.evaluate(VISIBLE, "header.top nav"), "phone: the menu is closed again on the new page")
        ok(not page.evaluate(VISIBLE, "table.fa-list thead"), "phone: firearms list without column headings (cards)")
        card = page.evaluate("""() => { const r = document.querySelector('table.fa-list tbody tr');
            const s = r && r.querySelector('td.c-serial');
            return r && {display: getComputedStyle(r).display, label: s && getComputedStyle(s, '::before').content,
                         head: getComputedStyle(r.querySelector('td.c-name')).flexBasis}; }""")
        ok(card and card["display"] == "flex" and "Serial" in (card["label"] or "") and card["head"] == "100%",
           f"phone: each firearm is a card – name on its own line, then the details and 'Serial' ({card})")
        for path in ("/", "/firearms", "/firearms/1", "/firearms/1/edit", "/firearms/new", "/ammo", "/accessories",
                     "/reports", "/lists", "/import", "/admin", "/transfer", "/help", "/search?q=glock"):
            page.goto(base + path); page.wait_for_load_state()
            w = page.evaluate(WIDE)
            ok(w["page"] <= w["W"] and not w["wide"], f"phone: {path} fits the screen ({w})")

        # --- tablet width: unchanged ---
        page.set_viewport_size({"width": 924, "height": 1300})
        page.goto(base + "/")
        ok(not page.evaluate(VISIBLE, "header.top .menu-toggle"), "tablet: no Menu button")
        ok(page.evaluate(VISIBLE, "header.top nav"), "tablet: the menu bar shows")
        page.goto(base + "/firearms")
        ok(page.evaluate(VISIBLE, "table.fa-list thead"), "tablet: firearms list as a table")
        b.close()
finally:
    srv.terminate()
print("\nALL PASSED" if not fails else f"\n{len(fails)} FAILED")
sys.exit(1 if fails else 0)

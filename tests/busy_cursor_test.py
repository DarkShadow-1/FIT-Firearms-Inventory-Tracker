"""3.0: the busy cursor. In a real browser (Chrome), each slow action – Back up now, Restore…, Replace this
copy, Export to file…, Open file…, Import, Reset – shows the hourglass and a disabled "Working…" button
while it runs, and the normal pointer once it's done.
Run:  python tests/busy_cursor_test.py        (needs playwright and Google Chrome or Chromium)"""
import shutil
import os, subprocess, sys, time, tempfile, urllib.request, secrets
from playwright.sync_api import sync_playwright
T = tempfile.mkdtemp()
env = {**os.environ, "FIT_EDITION": "docker", "FIT_DB_KEY": secrets.token_hex(32), "FIT_BACKUP_PASSWORD": "busy-test-password",
       "FIT_SESSION_SECRET": "s"*40, "FIT_ENCRYPTION_KEY": "k"*40, "FIT_DATA_DIR": T+"/d", "FIT_BACKUP_DIR": T+"/b",
       "FIT_BACKUPS_ENABLED": "false", "FIT_SECURE_COOKIES": "false"}
env.pop("DATABASE_URL", None)
py = sys.executable
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
subprocess.run([py, "-m", "app.cli", "prepare-db"], env=env, check=True, capture_output=True)
srv = subprocess.Popen([py, "-m", "uvicorn", "app.main:app", "--port", "8765"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
for _ in range(60):
    try: urllib.request.urlopen("http://127.0.0.1:8765/healthz"); break
    except Exception: time.sleep(0.5)
fails = []
def ok(c, m):
    print(("  PASS " if c else "  FAIL ") + m, flush=True); c or fails.append(m)
STATE = """() => ({cls: document.documentElement.classList.contains('fit-busy'),
                  cursor: getComputedStyle(document.body).cursor})"""
# runs after FIT's own submit handler: records what it did, then stops the submit (so the page stays)
CATCH = """() => { window.__busy = null; document.addEventListener('submit', e => {
    const b = e.submitter; e.preventDefault();
    setTimeout(() => { window.__busy = {cls: document.documentElement.classList.contains('fit-busy'),
        cursor: getComputedStyle(document.body).cursor, text: b && b.textContent, disabled: b && b.disabled}; }, 50);
  }, {once: true}); }"""
def check_form(page, sel, name):
    page.evaluate(CATCH)
    page.locator(sel).first.click()
    page.wait_for_function("() => window.__busy !== null", timeout=5000)
    st = page.evaluate("() => window.__busy")
    ok(st["cls"] and st["cursor"] == "wait" and st["text"] == "Working…" and st["disabled"],
       f"{name}: hourglass, button says Working… and is disabled ({st})")
base = "http://127.0.0.1:8765"
try:
    with sync_playwright() as p:
        chrome = os.environ.get("FIT_TEST_CHROME") or next((c for c in (shutil.which("google-chrome"), shutil.which("chromium"),
                    shutil.which("chromium-browser")) if c), None)
        b = p.chromium.launch(executable_path=chrome) if chrome else p.chromium.launch()
        page = b.new_page()
        page.goto(base + "/setup")
        page.fill("input[name=username]", "dave"); page.fill("input[name=password]", "correct-horse-1"); page.fill("input[name=confirm]", "correct-horse-1")
        page.click("button[type=submit]"); page.wait_for_load_state()
        page.goto(base + "/login")
        if page.locator("input[name=username]").count():
            page.fill("input[name=username]", "dave"); page.fill("input[name=password]", "correct-horse-1")
            page.click("button[type=submit]"); page.wait_for_load_state()
        page.goto(base + "/admin")
        st = page.evaluate(STATE); ok(not st["cls"] and st["cursor"] != "wait", "Admin: normal pointer to start")

        check_form(page, "form[action='/admin/backup'] button", "Back up now")
        page.goto(base + "/admin"); page.locator("form[action='/admin/backup'] button").first.click(); page.wait_for_load_state()
        st = page.evaluate(STATE); ok(not st["cls"] and "Backup saved" in page.content(), "… after the backup: pointer back, 'Backup saved'")

        check_form(page, "form[action='/admin/restore'] button", "Restore…")
        page.goto(base + "/admin"); page.locator("form[action='/admin/restore'] button").first.click(); page.wait_for_load_state()
        ok("/admin/transfer/import/" in page.url and not page.evaluate(STATE)["cls"], "… the preview opens with the normal pointer")

        page.on("dialog", lambda d: d.accept())
        check_form(page, "button.danger:has-text('Replace')", "Replace this copy")
        page.reload(); page.locator("button.danger:has-text('Replace')").click(); page.wait_for_load_state()
        ok(not page.evaluate(STATE)["cls"], f"… after replacing: pointer back ({page.url})")

        # Export to file… (fetch): hold the request, look, release
        page.goto(base + "/admin/transfer")
        page.fill("#xp-pass", "export-pass-123"); page.fill("#xp-confirm", "export-pass-123")
        held = []
        page.route("**/admin/transfer/export", lambda r: held.append(r))
        page.evaluate("() => { window.showSaveFilePicker = undefined }")
        with page.expect_download(timeout=30000) as dl:
            page.click("[data-action=export]")
            page.wait_for_timeout(500)
            st = page.evaluate(STATE)
            txt = page.locator("[data-action=export]").text_content()
            ok(st["cls"] and st["cursor"] == "wait" and txt == "Working…", f"Export to file…: hourglass while the file is made ({st}, {txt})")
            for _ in range(30):
                if held: break
                page.wait_for_timeout(100)
            held.pop().continue_()
        page.wait_for_timeout(500)
        st = page.evaluate(STATE)
        ok(not st["cls"] and page.locator("[data-action=export]").text_content().startswith("Export"), f"… pointer back when saved ({dl.value.suggested_filename})")
        path = T + "/x.fit"; dl.value.save_as(path)

        page.set_input_files("form[action='/admin/transfer/import'] input[type=file]", path)
        pw = page.locator("form[action='/admin/transfer/import'] input[type=password]")
        if pw.count(): pw.fill("export-pass-123")
        check_form(page, "form[action='/admin/transfer/import'] button[type=submit]", "Open file…")

        page.goto(base + "/import")
        page.set_input_files("form[action='/import'] input[type=file]", "app/assets/FIT Example Spreadsheet.xlsx")
        check_form(page, "form[action='/import'] button[type=submit]", "Import (spreadsheet)")
        page.reload(); page.set_input_files("form[action='/import'] input[type=file]", "app/assets/FIT Example Spreadsheet.xlsx")
        page.locator("form[action='/import'] button[type=submit]").first.click(); page.wait_for_load_state()
        ok(not page.evaluate(STATE)["cls"], "… the import preview opens with the normal pointer")
        if page.locator("form[data-busy] button[type=submit]").count():
            check_form(page, "form[data-busy] button[type=submit]", "Import (confirm)")

        page.goto(base + "/admin/reset")
        ok(page.locator("form[action='/admin/reset'][data-busy]").count() == 1, "Reset database form is marked busy too")
        page.go_back(); page.wait_for_load_state()
        ok(not page.evaluate(STATE)["cls"], "Back button: never left busy")
        b.close()
finally:
    srv.terminate()
print("BUSY TEST PASSED" if not fails else f"{len(fails)} FAILED"); sys.exit(1 if fails else 0)

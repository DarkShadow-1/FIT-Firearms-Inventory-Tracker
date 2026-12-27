"""Download the PDF engine – Chrome headless shell (Chrome for Testing, stable) – into desktop/vendor.
Used by the build on GitHub:  python desktop/get_pdf_engine.py win64|mac-arm64|mac-x64|linux64|linux-arm64
Chrome for Testing has no Linux ARM64 build, so for linux-arm64 the same headless shell comes from
Playwright's Chromium builds (BSD-licensed Chromium, built by Microsoft)."""
import io
import json
import os
import stat
import sys
import urllib.request
import zipfile
from pathlib import Path

platform = sys.argv[1] if len(sys.argv) > 1 else "mac-arm64"
PLAYWRIGHT = "1.66.1"
if platform == "linux-arm64":
    import shutil
    import subprocess
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", f"playwright=={PLAYWRIGHT}"], check=True)
    subprocess.run([sys.executable, "-m", "playwright", "install", "chromium-headless-shell"], check=True)
    cache = Path.home() / ".cache" / "ms-playwright"
    shells = sorted(cache.glob("chromium_headless_shell-*"))
    if not shells:
        sys.exit("Playwright did not download the headless shell")
    exe = next(p for p in shells[-1].rglob("*") if p.name in ("headless_shell", "chrome-headless-shell") and p.is_file())
    out = Path(__file__).resolve().parent / "vendor"
    shutil.rmtree(out, ignore_errors=True)
    shutil.copytree(exe.parent, out / exe.parent.name, symlinks=True)
    (out / "VERSION.txt").write_text(f"Chromium headless shell from Playwright {PLAYWRIGHT} ({shells[-1].name})\n")
    print("saved to", out, sum(f.stat().st_size for f in out.rglob('*') if f.is_file()) // 1_000_000, "MB")
    sys.exit(0)
index = "https://googlechromelabs.github.io/chrome-for-testing/last-known-good-versions-with-downloads.json"
data = json.load(urllib.request.urlopen(index, timeout=60))
stable = data["channels"]["Stable"]
url = next(d["url"] for d in stable["downloads"]["chrome-headless-shell"] if d["platform"] == platform)
print(f"Chrome headless shell {stable['version']} ({platform})")
blob = urllib.request.urlopen(url, timeout=300).read()
out = Path(__file__).resolve().parent / "vendor"
out.mkdir(exist_ok=True)
with zipfile.ZipFile(io.BytesIO(blob)) as z:
    for info in z.infolist():
        target = out / info.filename
        if info.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        full_mode = info.external_attr >> 16
        if stat.S_ISLNK(full_mode):          # keep symbolic links as links
            if target.exists() or target.is_symlink():
                target.unlink()
            os.symlink(z.read(info).decode(), target)
            continue
        target.write_bytes(z.read(info))
        mode = full_mode & 0o777
        if mode & 0o111 or target.name in ("chrome-headless-shell",):
            target.chmod(target.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
(out / "VERSION.txt").write_text(stable["version"])
print("saved to", out, sum(f.stat().st_size for f in out.rglob('*') if f.is_file()) // 1_000_000, "MB")

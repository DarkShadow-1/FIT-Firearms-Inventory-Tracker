"""Windows on ARM (FIT 2.6): download a private .NET runtime (with the Windows Desktop part) for the
app window. pywebview's window uses .NET Windows Forms through pythonnet; on ARM64 the built-in .NET
Framework loader isn't available, so FIT ships .NET 10 (LTS) in its own folder – nothing is installed
on the PC.  Used by the build:  python desktop/get_dotnet.py win-arm64  -> desktop/dotnet"""
import hashlib
import io
import json
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

rid = sys.argv[1] if len(sys.argv) > 1 else "win-arm64"
channel = "10.0"
meta = json.load(urllib.request.urlopen(
    f"https://builds.dotnet.microsoft.com/dotnet/release-metadata/{channel}/releases.json", timeout=60))
rel = next(r for r in meta["releases"] if r["release-version"] == meta["latest-release"])
out = Path(__file__).resolve().parent / "dotnet"
shutil.rmtree(out, ignore_errors=True)
out.mkdir()
versions = {}
for part, prefix in (("runtime", "dotnet-runtime"), ("windowsdesktop", "windowsdesktop-runtime")):
    f = next(x for x in rel[part]["files"] if x.get("rid") == rid and x["name"].endswith(".zip")
             and x["name"].startswith(prefix))
    blob = urllib.request.urlopen(f["url"], timeout=600).read()
    if hashlib.sha512(blob).hexdigest().lower() != f["hash"].lower():
        sys.exit(f"Checksum mismatch for {f['name']}")
    zipfile.ZipFile(io.BytesIO(blob)).extractall(out)
    versions[part] = rel[part]["version"]
    print(f"{f['name']} {rel[part]['version']}: {len(blob) // 1_000_000} MB, checksum OK")
cfg = {"runtimeOptions": {"tfm": f"net{channel}", "rollForward": "LatestPatch", "frameworks": [
    {"name": "Microsoft.NETCore.App", "version": versions["runtime"]},
    {"name": "Microsoft.WindowsDesktop.App", "version": versions["windowsdesktop"]}]}}
(out / "fit.runtimeconfig.json").write_text(json.dumps(cfg, indent=2))
(out / "VERSION.txt").write_text(f".NET {versions['runtime']} (Windows Desktop {versions['windowsdesktop']}) {rid}\n")
print("saved to", out, sum(p.stat().st_size for p in out.rglob("*") if p.is_file()) // 1_000_000, "MB")

# PyInstaller build recipe for the FIT desktop apps:  pyinstaller desktop/fit.spec
#   Windows (x64 and ARM64) -> dist/FIT/FIT.exe      macOS (Apple Silicon and Intel) -> dist/FIT.app
#   Linux (x64 and ARM64)   -> dist/FIT/FIT, made into an AppImage by the build (desktop/make_appimage.sh)
import os
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
IS_MAC = sys.platform == "darwin"
IS_LINUX = sys.platform.startswith("linux")
VERSION = open(os.path.join(ROOT, "app", "__init__.py")).read().split('__version__ = "')[1].split('"')[0]

datas = [
    (os.path.join(ROOT, "app", "templates"), "app/templates"),
    (os.path.join(ROOT, "app", "static"), "app/static"),
    (os.path.join(ROOT, "app", "assets"), "app/assets"),
    (os.path.join(ROOT, "migrations"), "migrations"),
    (os.path.join(ROOT, "alembic.ini"), "."),
]
if IS_LINUX:
    datas.append((os.path.join(SPECPATH, "fit.png"), "."))      # the applications-menu icon
else:
    datas += collect_data_files("webview")                     # Linux uses the web browser

binaries = []
# macOS PDF engine (Chrome headless shell) is NOT packaged here: the build copies desktop/vendor
# unchanged into FIT.app/Contents/Resources/pdf-engine afterwards (see .github/workflows/desktop.yml).

hidden = (collect_submodules("app") + collect_submodules("uvicorn") + collect_submodules("alembic")
          + ["selftest", "secret_store", "sqlalchemy.dialects.sqlite", "pi_heif", "multipart",
             "keyring.backends.Windows", "keyring.backends.macOS",
             "sqlcipher3", "sqlcipher3.dbapi2",    # encrypted database (SQLCipher)
             "certifi"])                          # trusted certificates for the update check (4.0)
if IS_LINUX:
    hidden += ["keyring.backends.SecretService", "secretstorage", "jeepney", "jeepney.io.blocking"]
elif not IS_MAC:
    hidden.append("win32ctypes.pywin32.win32cred")

a = Analysis(
    [os.path.join(SPECPATH, "fit_desktop.py")],
    pathex=[ROOT, SPECPATH],
    binaries=binaries,
    datas=datas,
    hiddenimports=hidden,
    excludes=["weasyprint", "psycopg", "tkinter", "matplotlib", "numpy"]
             + (["webview", "gi", "PyQt5", "PyQt6", "PySide6", "qtpy"] if IS_LINUX else []),
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="FIT",
    icon=None if IS_LINUX else os.path.join(SPECPATH, "fit.icns" if IS_MAC else "fit.ico"),
    console=False,
    upx=False,
    argv_emulation=False,
    target_arch=None,
)
coll = COLLECT(exe, a.binaries, a.datas, name="FIT", upx=False)

if IS_MAC:
    app = BUNDLE(
        coll,
        name="FIT.app",
        icon=os.path.join(SPECPATH, "fit.icns"),
        bundle_identifier="io.github.darkshadow-1.fit",
        version=VERSION,
        info_plist={
            "CFBundleName": "FIT",
            "CFBundleDisplayName": "FIT – Firearms Inventory Tracker",
            "CFBundleShortVersionString": VERSION,
            "CFBundleVersion": VERSION,
            "LSMinimumSystemVersion": "12.0",
            "NSHighResolutionCapable": True,
            "LSApplicationCategoryType": "public.app-category.productivity",
            "NSHumanReadableCopyright": "FIT – Firearms Inventory Tracker",
        },
    )

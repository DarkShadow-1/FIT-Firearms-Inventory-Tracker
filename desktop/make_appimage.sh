#!/usr/bin/env bash
# Make the Linux AppImage from the PyInstaller build (FIT 2.6).
#   bash desktop/make_appimage.sh <version> <x64|arm64> [appimagetool]
# Needs: dist/FIT (pyinstaller desktop/fit.spec), desktop/vendor (the PDF engine, optional),
# and appimagetool (downloaded if not given). Writes dist/FIT-<version>-linux-<arch>.AppImage
set -euo pipefail
VERSION="$1"; ARCH="$2"; TOOL="${3:-}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
APPDIR="$ROOT/build/AppDir"
rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/lib/fit" "$APPDIR/usr/share/doc/fit" "$APPDIR/usr/share/applications" \
         "$APPDIR/usr/share/icons/hicolor/512x512/apps"

cp -a "$ROOT/dist/FIT/." "$APPDIR/usr/lib/fit/"
if [ -d "$ROOT/desktop/vendor" ]; then
  cp -a "$ROOT/desktop/vendor" "$APPDIR/usr/lib/fit/pdf-engine"
fi
cp "$ROOT/LICENSE" "$APPDIR/usr/share/doc/fit/LICENSE.txt"
cp "$ROOT/THIRD_PARTY_LICENSES.txt" "$APPDIR/usr/share/doc/fit/THIRD_PARTY_LICENSES.txt"
cp "$ROOT/desktop/fit.png" "$APPDIR/usr/share/icons/hicolor/512x512/apps/fit-firearms-inventory.png"
cp "$ROOT/desktop/fit.png" "$APPDIR/fit-firearms-inventory.png"
cp "$ROOT/desktop/fit.png" "$APPDIR/.DirIcon"

cat > "$APPDIR/fit-firearms-inventory.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=FIT – Firearms Inventory Tracker
GenericName=Firearms inventory
Comment=Catalog firearms, ammo and accessories
Exec=FIT
Icon=fit-firearms-inventory
Terminal=false
Categories=Office;Database;
EOF
cp "$APPDIR/fit-firearms-inventory.desktop" "$APPDIR/usr/share/applications/"

cat > "$APPDIR/AppRun" <<'EOF'
#!/bin/sh
# FIT – Firearms Inventory Tracker (AppImage entry point)
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/usr/lib/fit/FIT" "$@"
EOF
chmod +x "$APPDIR/AppRun" "$APPDIR/usr/lib/fit/FIT"

case "$ARCH" in
  x64) AI_ARCH=x86_64 ;;
  arm64) AI_ARCH=aarch64 ;;
  *) echo "unknown arch $ARCH"; exit 1 ;;
esac
if [ -z "$TOOL" ]; then
  TOOL="$ROOT/build/appimagetool"
  curl -fsSL -o "$TOOL" "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-$AI_ARCH.AppImage"
  chmod +x "$TOOL"
fi
OUT="$ROOT/dist/FIT-$VERSION-linux-$ARCH.AppImage"
# --appimage-extract-and-run: build machines (and containers) often have no FUSE
ARCH="$AI_ARCH" APPIMAGE_EXTRACT_AND_RUN=1 "$TOOL" --no-appstream "$APPDIR" "$OUT"
chmod +x "$OUT"
ls -la "$OUT"

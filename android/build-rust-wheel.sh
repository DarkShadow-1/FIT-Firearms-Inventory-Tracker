#!/usr/bin/env bash
# Build one Rust (maturin / PyO3) package for Android – called by build-wheels.sh.
#   build-rust-wheel.sh <source dir> <target triple> <static deps prefix> <wheel dir>
# Needs TC, CC_X, API, JOBS from build-wheels.sh and the Android Python that cibuildwheel downloaded.
set -euo pipefail
SRC="$1"; TRIPLE="$2"; DEPS="$3"; OUT="$4"
T_UNDER="${TRIPLE//-/_}"
T_UPPER="$(echo "$T_UNDER" | tr a-z A-Z)"

# The Android Python for this target (python.org's build, cached by cibuildwheel): its headers,
# libpython and sysconfig data are what PyO3 builds against.
CACHE="${CIBW_CACHE_PATH:-$HOME/.cache/cibuildwheel}"
tgz=$(ls "$CACHE"/python-3.13*-"$TRIPLE".tar.gz 2>/dev/null | sort -V | tail -1 || true)
[ -n "$tgz" ] || { echo "No Android Python for $TRIPLE in $CACHE"; ls -la "$CACHE" || true; exit 1; }
PYDIR="$(dirname "$DEPS")/android-python"
if [ ! -d "$PYDIR/prefix" ]; then mkdir -p "$PYDIR"; tar -xzf "$tgz" -C "$PYDIR"; fi
PREFIX="$PYDIR/prefix"
LIBDIR="$PREFIX/lib"
ls "$LIBDIR"/libpython3.13.so "$LIBDIR"/python3.13/_sysconfigdata_*.py

python3 -m pip install -q "maturin>=1.16,<2" "cffi>=2" setuptools

export PYO3_CROSS_LIB_DIR="$LIBDIR" PYO3_CROSS_PYTHON_VERSION=3.13 PYO3_CROSS=1
export ANDROID_API_LEVEL="$API"
export "CARGO_TARGET_${T_UPPER}_LINKER=$CC_X"
export "CC_${T_UNDER}=$CC_X" "AR_${T_UNDER}=$TC/bin/llvm-ar" "RANLIB_${T_UNDER}=$TC/bin/llvm-ranlib"
export "CFLAGS_${T_UNDER}=-fPIC -O2 -I$PREFIX/include/python3.13 -I$PREFIX/include"
# 16 KB pages (Android 15+ devices) and Python's library for the extension module
export "CARGO_TARGET_${T_UPPER}_RUSTFLAGS=-C link-arg=-Wl,-z,max-page-size=16384 -C link-arg=-L$LIBDIR"
export OPENSSL_DIR="$DEPS" OPENSSL_STATIC=1 OPENSSL_NO_VENDOR=1
export CARGO_BUILD_JOBS="$JOBS"
rustup target add "$TRIPLE" >/dev/null 2>&1 || true

cd "$SRC"
python3 -m maturin build --release --target "$TRIPLE" -i "$(command -v python3)" \
  --compatibility off --out "$OUT"
ls -la "$OUT"

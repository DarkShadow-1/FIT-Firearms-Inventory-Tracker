#!/usr/bin/env bash
# Build FIT's compiled Python libraries for Android (Python 3.13) with cibuildwheel.
#
#   android/build-wheels.sh arm64_v8a     (tablets and phones)
#   android/build-wheels.sh x86_64        (the emulator on GitHub)
#
# Needs: Linux x86_64, ANDROID_HOME (Android SDK) with an NDK, java, Rust (rustup), python3.13.
# OpenSSL, libffi, zlib, libjpeg-turbo, libwebp, libde265 and libheif are built first as static libraries and built into the wheels,
# so nothing extra has to be shipped. Wheels go to android/wheels/<arch>/.
set -euo pipefail

ARCH="${1:?arch: arm64_v8a or x86_64}"
case "$ARCH" in
  arm64_v8a) TRIPLE=aarch64-linux-android; OSSL_TARGET=android-arm64;  ABI=arm64-v8a ;;
  x86_64)    TRIPLE=x86_64-linux-android;  OSSL_TARGET=android-x86_64; ABI=x86_64 ;;
  *) echo "unknown arch $ARCH"; exit 2 ;;
esac
API=24
HERE="$(cd "$(dirname "$0")" && pwd)"
WORK="$HERE/build/$ARCH"
DEPS="$WORK/deps"
OUT="$HERE/wheels/$ARCH"
mkdir -p "$WORK/src" "$DEPS" "$OUT"

NDK="${ANDROID_NDK_HOME:-${ANDROID_NDK_LATEST_HOME:-}}"
[ -d "$NDK" ] || { echo "No Android NDK (set ANDROID_NDK_HOME)"; exit 2; }
TC="$NDK/toolchains/llvm/prebuilt/linux-x86_64"
CC_X="$TC/bin/${TRIPLE}${API}-clang"
JOBS="$(nproc)"

OPENSSL_TAG="${OPENSSL_TAG:?set OPENSSL_TAG, e.g. openssl-3.5.4}"
JPEG_TAG="${JPEG_TAG:?set JPEG_TAG, e.g. 3.1.2}"
FFI_TAG="${FFI_TAG:?set FFI_TAG, e.g. v3.5.2}"
WEBP_TAG="${WEBP_TAG:?set WEBP_TAG, e.g. v1.6.0}"
DE265_VER="${DE265_VER:-1.1.0}"        # as pi-heif 1.4.0 bundles
HEIF_VER="${HEIF_VER:-1.23.0}"
ZLIB_VER="${ZLIB_VER:-1.3.1}"

fetch() {  # url dir
  [ -d "$2" ] && return 0
  mkdir -p "$2"
  curl -fsSL "$1" | tar -xz -C "$2" --strip-components=1
}

# ---- zlib (static) -------------------------------------------------------------------------
if [ ! -f "$DEPS/lib/libz.a" ]; then
  fetch "https://github.com/madler/zlib/releases/download/v$ZLIB_VER/zlib-$ZLIB_VER.tar.gz" "$WORK/src/zlib"
  (cd "$WORK/src/zlib" && CC="$CC_X" AR="$TC/bin/llvm-ar" RANLIB="$TC/bin/llvm-ranlib" CFLAGS="-fPIC -O2" \
     ./configure --static --prefix="$DEPS" >/dev/null && make -j"$JOBS" >/dev/null && make install >/dev/null)
fi

# ---- libffi (static; Android's Python has the library but not its header) ---------------------
if [ ! -f "$DEPS/lib/libffi.a" ]; then
  fetch "https://github.com/libffi/libffi/releases/download/$FFI_TAG/libffi-${FFI_TAG#v}.tar.gz" "$WORK/src/libffi"
  (cd "$WORK/src/libffi" && CC="$CC_X" AR="$TC/bin/llvm-ar" RANLIB="$TC/bin/llvm-ranlib" CFLAGS="-fPIC -O2" \
     ./configure --host="$TRIPLE" --prefix="$DEPS" --libdir="$DEPS/lib" --disable-shared --enable-static \
       --with-pic --disable-docs --disable-multi-os-directory >/dev/null \
   && make -j"$JOBS" >/dev/null && make install >/dev/null)
fi

# ---- libjpeg-turbo (static) -----------------------------------------------------------------
if [ ! -f "$DEPS/lib/libjpeg.a" ]; then
  fetch "https://github.com/libjpeg-turbo/libjpeg-turbo/releases/download/$JPEG_TAG/libjpeg-turbo-$JPEG_TAG.tar.gz" "$WORK/src/jpeg"
  cmake -S "$WORK/src/jpeg" -B "$WORK/src/jpeg/build" -G "Unix Makefiles" \
    -DCMAKE_TOOLCHAIN_FILE="$NDK/build/cmake/android.toolchain.cmake" -DANDROID_ABI="$ABI" \
    -DANDROID_PLATFORM="android-$API" -DCMAKE_BUILD_TYPE=Release -DENABLE_SHARED=OFF \
    -DCMAKE_POSITION_INDEPENDENT_CODE=ON -DWITH_TURBOJPEG=OFF -DCMAKE_INSTALL_PREFIX="$DEPS" \
    -DCMAKE_INSTALL_LIBDIR=lib >/dev/null
  cmake --build "$WORK/src/jpeg/build" -j"$JOBS" >/dev/null
  cmake --install "$WORK/src/jpeg/build" >/dev/null
fi

ndk_cmake() {  # src build-dir extra-args...: configure, build and install a CMake project for Android
  local src="$1" b="$2"; shift 2
  cmake -S "$src" -B "$b" -G "Unix Makefiles" \
    -DCMAKE_TOOLCHAIN_FILE="$NDK/build/cmake/android.toolchain.cmake" -DANDROID_ABI="$ABI" \
    -DANDROID_PLATFORM="android-$API" -DANDROID_STL=c++_static -DCMAKE_BUILD_TYPE=Release \
    -DBUILD_SHARED_LIBS=OFF -DCMAKE_POSITION_INDEPENDENT_CODE=ON -DCMAKE_INSTALL_PREFIX="$DEPS" \
    -DCMAKE_INSTALL_LIBDIR=lib -DCMAKE_FIND_ROOT_PATH="$DEPS" -DCMAKE_PREFIX_PATH="$DEPS" \
    -DCMAKE_POLICY_VERSION_MINIMUM=3.5 "$@" >/dev/null
  cmake --build "$b" -j"$JOBS" >/dev/null
  cmake --install "$b" >/dev/null
}

# ---- libwebp (static; WebP photos in Pillow) ------------------------------------------------
if [ ! -f "$DEPS/lib/libwebp.a" ]; then
  fetch "https://github.com/webmproject/libwebp/archive/refs/tags/$WEBP_TAG.tar.gz" "$WORK/src/webp"
  ndk_cmake "$WORK/src/webp" "$WORK/src/webp/build" -DWEBP_BUILD_ANIM_UTILS=OFF -DWEBP_BUILD_CWEBP=OFF \
    -DWEBP_BUILD_DWEBP=OFF -DWEBP_BUILD_GIF2WEBP=OFF -DWEBP_BUILD_IMG2WEBP=OFF -DWEBP_BUILD_VWEBP=OFF \
    -DWEBP_BUILD_WEBPINFO=OFF -DWEBP_BUILD_WEBPMUX=OFF -DWEBP_BUILD_EXTRAS=OFF -DWEBP_ENABLE_SWAP_16BIT_CSP=OFF
  # Pillow links -lwebp only; libwebp needs libsharpyuv, so put those objects into libwebp.a
  mkdir -p "$WORK/src/sharpyuv-o" && (cd "$WORK/src/sharpyuv-o" && "$TC/bin/llvm-ar" x "$DEPS/lib/libsharpyuv.a" \
    && "$TC/bin/llvm-ar" rs "$DEPS/lib/libwebp.a" ./*.o)
fi

# ---- libde265 + libheif (static; iPhone HEIC photos through pi-heif – the same versions it bundles)
if [ ! -f "$DEPS/lib/libde265.a" ]; then
  fetch "https://github.com/strukturag/libde265/releases/download/v$DE265_VER/libde265-$DE265_VER.tar.gz" "$WORK/src/de265"
  ndk_cmake "$WORK/src/de265" "$WORK/src/de265/build" -DENABLE_SDL=OFF -DENABLE_DECODER=OFF -DENABLE_ENCODER=OFF
fi
if [ ! -f "$DEPS/lib/libheif.a" ]; then
  fetch "https://github.com/strukturag/libheif/releases/download/v$HEIF_VER/libheif-$HEIF_VER.tar.gz" "$WORK/src/heif"
  ndk_cmake "$WORK/src/heif" "$WORK/src/heif/build" \
    -DLIBDE265_INCLUDE_DIR="$DEPS/include" -DLIBDE265_LIBRARY="$DEPS/lib/libde265.a" \
    -DWITH_LIBDE265=ON -DWITH_LIBDE265_PLUGIN=OFF -DWITH_X265=OFF -DWITH_X265_PLUGIN=OFF \
    -DWITH_OPENJPH_DECODER=OFF -DWITH_OPENJPH_ENCODER=OFF -DWITH_OpenH264_DECODER=OFF \
    -DWITH_OpenH264_ENCODER=OFF -DWITH_HEADER_COMPRESSION=OFF -DWITH_AOM_DECODER=OFF \
    -DWITH_AOM_ENCODER=OFF -DWITH_RAV1E=OFF -DWITH_DAV1D=OFF -DWITH_SvtEnc=OFF -DWITH_KVAZAAR=OFF \
    -DWITH_JPEG_DECODER=OFF -DWITH_JPEG_ENCODER=OFF -DWITH_OpenJPEG_DECODER=OFF \
    -DWITH_OpenJPEG_ENCODER=OFF -DWITH_FFMPEG_DECODER=OFF -DWITH_UNCOMPRESSED_CODEC=OFF \
    -DENABLE_PLUGIN_LOADING=OFF -DWITH_LIBSHARPYUV=OFF -DWITH_EXAMPLES=OFF \
    -DWITH_EXAMPLE_HEIF_VIEW=OFF -DWITH_GDK_PIXBUF=OFF -DBUILD_TESTING=OFF -DWITH_FUZZERS=OFF
fi

# ---- OpenSSL (static, no legacy provider) --------------------------------------------------
if [ ! -f "$DEPS/lib/libcrypto.a" ]; then
  fetch "https://github.com/openssl/openssl/releases/download/$OPENSSL_TAG/$OPENSSL_TAG.tar.gz" "$WORK/src/openssl"
  (cd "$WORK/src/openssl" && PATH="$TC/bin:$PATH" ANDROID_NDK_ROOT="$NDK" \
     ./Configure "$OSSL_TARGET" -D__ANDROID_API__=$API no-shared no-tests no-docs no-legacy no-module \
       --prefix="$DEPS" --libdir=lib >/dev/null \
   && PATH="$TC/bin:$PATH" ANDROID_NDK_ROOT="$NDK" make -j"$JOBS" >/dev/null \
   && make install_sw >/dev/null)
fi
ls -la "$DEPS/lib"

# ---- the Python packages ---------------------------------------------------------------------
# Versions: exactly what pip picks for requirements-desktop.txt, so Android matches the other editions.
python3 -m pip install -q --dry-run --ignore-installed --report "$WORK/report.json" -r "$HERE/../requirements-desktop.txt"
declare -A PKG
while read -r n v; do PKG[$n]=$v; done < <(python3 -c "
import json, sys
want = {'cffi', 'argon2-cffi-bindings', 'cryptography', 'pillow', 'pydantic-core', 'sqlcipher3', 'pi-heif'}
for i in json.load(open(sys.argv[1]))['install']:
    m = i['metadata']; n = m['name'].lower().replace('_', '-')
    if n in want: print(n, m['version'])
" "$WORK/report.json")
for name in "${!PKG[@]}"; do echo "  $name ${PKG[$name]}"; done

python3 -m pip install -q "cibuildwheel==${CIBW_VERSION:-4.4.0}"

export CIBW_PLATFORM=android CIBW_ARCHS="$ARCH" CIBW_BUILD="cp313-*" CIBW_BUILD_FRONTEND=build
export CIBW_BEFORE_ALL=true CIBW_BEFORE_BUILD=true JOBS TC CC_X API   # ignore the packages' own CI steps (e.g. Pillow's)
export CIBW_TEST_SKIP="*"
export CIBW_ENABLE=cpython-prerelease  # replaces packages' own "enable" lists that this cibuildwheel does not know            # FIT's own test runs the wheels in the emulator, inside the app
export ANDROID_API_LEVEL=$API
# Passed to every build (plain variables; android.py only sets the compiler flags).
COMMON="OPENSSL_DIR=$DEPS OPENSSL_STATIC=1 OPENSSL_NO_VENDOR=1 CRYPTOGRAPHY_OPENSSL_NO_LEGACY=1"

failed=()
# cffi first: it brings cibuildwheel's Android Python, which the Rust builds use too.
for name in cffi argon2-cffi-bindings pillow pi-heif sqlcipher3 cryptography pydantic-core; do
  v="${PKG[$name]}"
  if ls "$OUT"/$(echo "$name" | tr - _)-"$v"-*.whl >/dev/null 2>&1; then echo "== $name $v: built already"; continue; fi
  echo "== $name $v"
  d="$WORK/pkg/$name"
  rm -rf "$d"; mkdir -p "$d"
  url=$(python3 -c "import json,urllib.request,sys; j=json.load(urllib.request.urlopen(f'https://pypi.org/pypi/$name/$v/json')); print([u['url'] for u in j['urls'] if u['packagetype']=='sdist'][0])")
  curl -fsSL "$url" | tar -xz -C "$d" --strip-components=1
  env_extra="$COMMON"
  unset CIBW_REPAIR_WHEEL_COMMAND
  case "$name" in
    cryptography|pydantic-core)
      # Rust (maturin): built directly – maturin's cross build needs a real host Python, which
      # cibuildwheel's Android build environment does not give it.
      if ! bash "$HERE/build-rust-wheel.sh" "$d" "$TRIPLE" "$DEPS" "$OUT"; then
        echo "::error::$name $v did not build for Android ($ARCH)"; failed+=("$name")
      fi
      continue
      ;;
    pillow)
      # Pillow finds libraries through *_ROOT; only the formats FIT uses (JPEG, PNG via zlib).
      env_extra="$env_extra JPEG_ROOT=$DEPS ZLIB_ROOT=$DEPS WEBP_ROOT=$DEPS"
      export CIBW_CONFIG_SETTINGS="platform-guessing=disable jpeg=enable zlib=enable webp=enable tiff=disable freetype=disable lcms=disable jpeg2000=disable imagequant=disable xcb=disable raqm=disable avif=disable"
      ;;
    sqlcipher3)
      # Link OpenSSL's libcrypto statically (setup.py would ask for a shared -lcrypto).
      python3 "$HERE/patch_sources.py" sqlcipher3 "$d" "$DEPS"
      unset CIBW_CONFIG_SETTINGS
      ;;
    argon2-cffi-bindings)
      # scikit-build-core does not link Python's library, which Android requires
      export CIBW_CONFIG_SETTINGS="cmake.define.CMAKE_MODULE_LINKER_FLAGS_INIT=-lpython3.13 cmake.define.CMAKE_SHARED_LINKER_FLAGS_INIT=-lpython3.13"
      # auditwheel cannot find libpython3.so (the stable-ABI library Chaquopy provides at run time)
      export CIBW_REPAIR_WHEEL_COMMAND="cp {wheel} {dest_dir}"
      ;;
    pi-heif)
      python3 "$HERE/patch_sources.py" pi-heif "$d" "$DEPS"
      env_extra="$env_extra LIBHEIF_ROOT=$DEPS"
      unset CIBW_CONFIG_SETTINGS
      ;;
    cffi)
      python3 "$HERE/patch_sources.py" cffi "$d" "$DEPS"
      unset CIBW_CONFIG_SETTINGS
      ;;
    *) unset CIBW_CONFIG_SETTINGS ;;
  esac
  # --config-file: our settings only, not the package's own [tool.cibuildwheel] (made for its own CI)
  printf "[tool.cibuildwheel]\n" > "$WORK/no-config.toml"
  if ! CIBW_ENVIRONMENT="$env_extra" python3 -m cibuildwheel "$d" --output-dir "$OUT" --config-file "$WORK/no-config.toml"; then
    echo "::error::$name $v did not build for Android ($ARCH)"; failed+=("$name")
  fi
done
ls -la "$OUT"
if [ ${#failed[@]} -gt 0 ]; then echo "FAILED: ${failed[*]}"; exit 1; fi

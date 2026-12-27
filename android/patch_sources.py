"""Point a package's setup.py at the static libraries built for Android (android/build-wheels.sh).

    python patch_sources.py <package> <source dir> <deps prefix>

cffi:       libffi (static) – Android's Python ships libffi without its header
sqlcipher3: OpenSSL libcrypto (static) – setup.py would ask for a shared -lcrypto
pi-heif:    libheif + libde265 (static, C++)
"""
import sys
from pathlib import Path

name, src, prefix = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
setup = src / "setup.py"
s = setup.read_text()


def replace(old: str, new: str) -> None:
    global s
    if old not in s:
        sys.exit(f"{name} setup.py changed: '{old}' not found – update android/patch_sources.py")
    s = s.replace(old, new, 1)


if name == "cffi":
    replace("if __name__ == '__main__':",
            f"# Android build: static libffi\n"
            f"include_dirs[:] = [{prefix + '/include'!r}]\nlibraries[:] = []\nlibrary_dirs[:] = []\n"
            f"extra_link_args[:] = [{prefix + '/lib/libffi.a'!r}]\n\n"
            "if __name__ == '__main__':")
elif name == "sqlcipher3":
    replace("library_dirs = include_dirs = []",
            f"library_dirs = []; include_dirs = ['./src', {prefix + '/include'!r}]")
    replace("extra_link_args.extend(['-lm', '-lcrypto'])",
            f"extra_link_args.extend(['-lm', {prefix + '/lib/libcrypto.a'!r}, '-llog'])")  # SQLCipher logs to logcat
    replace("    import conan\n", "    raise ImportError  # Android build: OpenSSL is given\n")
elif name == "pi-heif":
    # static libheif + libde265 (C++), and no host /usr/include (this is a cross build)
    old = 'self._update_extension("_pi_heif", ["heif"], extra_compile_args=["-O3", "-Werror"])'
    if old not in s:
        sys.exit("pi-heif setup.py changed – update android/patch_sources.py")
    i = s.rindex(old)                       # the Linux branch (the last one)
    s = s[:i] + ('self._update_extension("_pi_heif", ["heif", "de265", "c++_static", "c++abi"], '
                 'extra_compile_args=["-O3"])') + s[i + len(old):]
    for d in ('self._add_directory(include_dirs, "/usr/local/include")',
              'self._add_directory(include_dirs, "/usr/include")',
              'self._add_directory(library_dirs, "/usr/local/lib")',
              'self._add_directory(library_dirs, "/usr/lib64")',
              'self._add_directory(library_dirs, "/usr/lib")',
              'self._add_directory(library_dirs, "/lib")'):
        replace(d, "pass  # Android build")
else:
    sys.exit(f"nothing to patch for {name}")
setup.write_text(s)
print(f"{name}: setup.py now uses the static libraries in {prefix}")

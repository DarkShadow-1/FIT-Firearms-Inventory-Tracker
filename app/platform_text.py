"""Words that differ between the desktop apps (Windows, Mac, Linux), for templates and messages."""
import platform
import sys

_WORDS = {
    "windows": {"OS_NAME": "Windows", "DEVICE": "PC", "APP_KIND": "Windows app",
                "KEY_STORE": "Windows Credential Manager", "KEY_STORE_SHORT": "Credential Manager",
                "KEY_ITEM": "Credential Manager entry", "DISK_ENCRYPTION":
                    "BitLocker or Device Encryption (Settings → Privacy &amp; security → Device encryption)",
                "DATA_DIR": r"%LOCALAPPDATA%\FIT"},
    "mac": {"OS_NAME": "macOS", "DEVICE": "Mac", "APP_KIND": "Mac app",
            "KEY_STORE": "the macOS Keychain", "KEY_STORE_SHORT": "the Keychain",
            "KEY_ITEM": "Keychain item", "DISK_ENCRYPTION": "FileVault (System Settings → Privacy &amp; Security)",
            "DATA_DIR": "~/Library/Application Support/FIT"},
    "linux": {"OS_NAME": "Linux", "DEVICE": "computer", "APP_KIND": "Linux app",
              "KEY_STORE": "the system keyring (GNOME Keyring or KDE Wallet)", "KEY_STORE_SHORT": "the keyring",
              "KEY_ITEM": "keyring entry", "DISK_ENCRYPTION": "full-disk encryption (LUKS – usually chosen when Linux is installed)",
              "DATA_DIR": "~/.local/share/FIT"},
    "android": {"OS_NAME": "Android", "DEVICE": "tablet", "APP_KIND": "Android app",
                "KEY_STORE": "the Android Keystore", "KEY_STORE_SHORT": "the Keystore",
                "KEY_ITEM": "Keystore entry", "DISK_ENCRYPTION": "Android's device encryption (on by default)",
                "DATA_DIR": "FIT's private app storage"},
}


def words(edition: str) -> dict:
    w = dict(_WORDS.get(edition, _WORDS["windows"]))
    w["LINUX"] = edition == "linux"
    w["ARCH"] = arch_label(edition)
    return w


def arch_label(edition: str = "") -> str:
    """The processor this copy of FIT was built for, in plain words."""
    m = platform.machine().lower()
    if sys.platform == "darwin":
        return "Apple Silicon" if m == "arm64" else "Intel"
    if m in ("arm64", "aarch64", "armv8l"):
        return "ARM64"
    if m in ("amd64", "x86_64", "x64"):
        return "x64"
    return m or "?"

import os
from pathlib import Path


def _bool(name: str, default: str) -> bool:
    return os.environ.get(name, default).strip().lower() in ("1", "true", "yes", "on")


class Settings:
    def __init__(self) -> None:
        self.data_dir = Path(os.environ.get("FIT_DATA_DIR", "/data"))
        self.edition = os.environ.get("FIT_EDITION", "docker")
        # Database. Desktop apps (2.0+) and Docker (3.0+): one SQLite file encrypted with SQLCipher
        # (AES-256) using FIT_DB_KEY – 64 hex characters, a 256-bit key. Docker keeps it in .env.
        self.db_key = os.environ.get("FIT_DB_KEY", "").strip()
        url = os.environ.get("DATABASE_URL", "").strip()
        # FIT 4 no longer runs on PostgreSQL (FIT 2.x Docker); check() explains how to upgrade.
        self.old_postgres = url.startswith("postgres")
        self.default_db = self.old_postgres or not url     # the container's /data/fit.db (not a test file)
        if self.default_db:
            url = f"sqlite:///{self.data_dir / 'fit.db'}"
        self.database_url = url
        self.session_secret = os.environ.get("FIT_SESSION_SECRET", "")
        self.encryption_key = os.environ.get("FIT_ENCRYPTION_KEY", "")
        self.backup_dir = Path(os.environ.get("FIT_BACKUP_DIR", "/backups"))
        self.backup_time = os.environ.get("FIT_BACKUP_TIME", "02:30")
        self.backup_keep = int(os.environ.get("FIT_BACKUP_KEEP", "30"))
        self.backups_enabled = _bool("FIT_BACKUPS_ENABLED", "true")
        self.idle_minutes = int(os.environ.get("FIT_IDLE_MINUTES", "30"))
        self.secure_cookies = _bool("FIT_SECURE_COOKIES", "true")
        # Backups as .fit transfer files protected with this password: desktop apps (kept in the
        # system's credential store by the launcher) and Docker 3.0+ (FIT_BACKUP_PASSWORD in .env).
        self.backup_password = os.environ.get("FIT_BACKUP_PASSWORD", "")
        # PDF engine: "weasyprint" (Docker) or "chromium" (desktop: Edge / Chrome headless)
        self.pdf_engine = os.environ.get("FIT_PDF_ENGINE", "weasyprint")
        self.browser_path = os.environ.get("FIT_BROWSER", "")
        # Shared secret that lets the desktop launcher call its own local server
        self.desktop_token = os.environ.get("FIT_DESKTOP_TOKEN", "")
        # Desktop app shown in the default web browser (Linux; `--browser` on Windows/Mac), FIT 2.6
        self.desktop_browser = os.environ.get("FIT_DESKTOP_BROWSER") == "1"
        # Where the desktop launcher keeps FIT's keys: "store" (system keyring) or "file"
        self.key_store = os.environ.get("FIT_KEY_STORE", "")
        # Photos and documents are encrypted (AES-256-GCM) with this key – see media_key.
        self.media_key_hex = os.environ.get("FIT_MEDIA_KEY", "").strip()

    @property
    def media_key(self):
        """32-byte key for photo and document files, or None (not encrypted).
        Desktop apps: FIT_MEDIA_KEY, which the launcher derives from the database key.
        Docker: derived from FIT_ENCRYPTION_KEY, so nothing new has to be kept safe."""
        if self.media_key_hex:
            return bytes.fromhex(self.media_key_hex)
        if self.is_desktop or len(self.encryption_key) < 16:
            return None
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.kdf.hkdf import HKDF
        return HKDF(algorithm=hashes.SHA256(), length=32, salt=None,
                    info=b"fit-media-v1").derive(self.encryption_key.encode("utf-8"))

    @property
    def is_desktop(self) -> bool:
        return self.edition != "docker"

    @property
    def media_dir(self) -> Path:
        return self.data_dir / "media"

    @property
    def import_dir(self) -> Path:
        return self.data_dir / "imports"

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    def check(self) -> None:
        missing = [n for n, v in (("FIT_SESSION_SECRET", self.session_secret),
                                  ("FIT_ENCRYPTION_KEY", self.encryption_key)) if len(v) < 16]
        if missing:
            raise RuntimeError(
                "FIT cannot start: set " + " and ".join(missing)
                + " (at least 16 characters, e.g. `openssl rand -hex 32`)."
            )
        if not self.is_desktop and (self.old_postgres or (self.default_db and not self.db_key)):
            raise RuntimeError(
                "FIT cannot start: " + ("this setup still uses the PostgreSQL database of FIT 2.x, which FIT 4 "
                                         "doesn't read." if self.old_postgres else "FIT_DB_KEY is missing from .env.")
                + " Upgrading from FIT 1.x or 2.x? Upgrade to FIT 3.3.0 first (it moves the data into the "
                "encrypted database), then to FIT 4 – see INSTALL-DOCKER.md, 'Upgrading from FIT 1.x or 2.x'."
                + ("" if self.old_postgres else " New install? Add FIT_DB_KEY= followed by the output of "
                   "`openssl rand -hex 32`."))
        if not self.is_desktop and self.db_key:
            import re
            if not re.fullmatch(r"[0-9a-fA-F]{64}", self.db_key):
                raise RuntimeError("FIT cannot start: FIT_DB_KEY must be 64 hex characters – make one with "
                                   "`openssl rand -hex 32`.")
            if len(self.backup_password) < 12:
                raise RuntimeError("FIT cannot start: set FIT_BACKUP_PASSWORD in .env (12+ characters, e.g. "
                                   "`openssl rand -base64 24`). Backups are encrypted with it.")

    def ensure_dirs(self) -> None:
        for p in (self.media_dir / "photos", self.media_dir / "documents", self.import_dir):
            p.mkdir(parents=True, exist_ok=True)


settings = Settings()

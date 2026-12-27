import os
from pathlib import Path

from sqlalchemy import create_engine, event, inspect
from sqlalchemy.orm import sessionmaker

from .config import settings

IS_SQLITE = settings.database_url.startswith("sqlite")

# The whole SQLite file is encrypted with SQLCipher (AES-256) using FIT_DB_KEY (64 hex characters =
# a 256-bit raw key): desktop apps (2.0+, from the system's credential store) and Docker (3.0+, from
# .env). Tests may run without a key (a plain SQLite file).
DB_KEY = settings.db_key if IS_SQLITE else ""

if IS_SQLITE:
    kw = {}
    if DB_KEY:
        import sqlcipher3.dbapi2 as _sqlcipher
        kw["module"] = _sqlcipher
    engine = create_engine(settings.database_url, future=True,
                           connect_args={"check_same_thread": False, "timeout": 30}, **kw)

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _record):
        cur = dbapi_conn.cursor()
        if DB_KEY:                       # must be the very first statement on the connection
            cur.execute(f"PRAGMA key = \"x'{DB_KEY}'\"")
            cur.execute("PRAGMA cipher_memory_security = OFF")   # skip wiping freed memory (speed)
            cur.execute("PRAGMA cache_size = -32000")            # keep ~32 MB of decrypted pages
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.close()
else:
    engine = create_engine(settings.database_url, pool_pre_ping=True, future=True)


def database_encryption() -> str:
    """Shown on the Admin page and in the self-test."""
    if not IS_SQLITE:
        return ""
    if not DB_KEY:
        return "off"
    with engine.connect() as c:
        v = c.exec_driver_sql("PRAGMA cipher_version").scalar()
    return f"on – SQLCipher {v}, AES-256"

SessionLocal = sessionmaker(bind=engine, expire_on_commit=False, future=True)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_database() -> None:
    """Create or upgrade the schema (desktop apps, and Docker 3.0+ on start: `cli prepare-db`)."""
    from alembic import command
    from alembic.config import Config

    root = Path(__file__).resolve().parent.parent
    cfg = Config(str(root / "alembic.ini")) if (root / "alembic.ini").exists() else Config()
    cfg.set_main_option("script_location", str(root / "migrations"))
    cfg.set_main_option("sqlalchemy.url", settings.database_url)
    cfg.attributes["configure_logger"] = False  # keep the app's logging
    if "firearms" not in inspect(engine).get_table_names():
        from .models import Base
        Base.metadata.create_all(engine)
        command.stamp(cfg, "head")
    else:
        command.upgrade(cfg, "head")

"""SQLAlchemy database engine, session factory, and initialization."""

from pathlib import Path
from typing import Generator

import bcrypt
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings


def _ensure_sqlite_dir(db_url: str) -> None:
    if db_url.startswith("sqlite:///"):
        raw_path = db_url.replace("sqlite:///", "", 1)
        if raw_path and raw_path != ":memory:":
            Path(raw_path).parent.mkdir(parents=True, exist_ok=True)


_ensure_sqlite_dir(settings.DATABASE_URL)

connect_args = (
    {"check_same_thread": False}
    if settings.DATABASE_URL.startswith("sqlite")
    else {}
)

engine = create_engine(
    settings.DATABASE_URL,
    connect_args=connect_args,
    pool_pre_ping=True,
)


if settings.DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _run_sqlite_migrations() -> None:
    """Add new columns to existing SQLite databases without losing operator data."""
    if not settings.DATABASE_URL.startswith("sqlite"):
        return
    migrations = [
        ("adapters", "driver_name", "VARCHAR(64) NOT NULL DEFAULT ''"),
        ("adapters", "pci_slot", "VARCHAR(64) NOT NULL DEFAULT ''"),
        ("adapters", "usb_serial", "VARCHAR(128) NOT NULL DEFAULT ''"),
        ("adapters", "mac_address", "VARCHAR(32) NOT NULL DEFAULT ''"),
        ("adapters", "vendor_device", "VARCHAR(32) NOT NULL DEFAULT ''"),
        ("adapters", "pinned_adapter_num", "INTEGER"),
        ("adapters", "persist_sat_symlinks", "BOOLEAN NOT NULL DEFAULT 0"),
        ("multiplexes", "dvr_buffer_size", "INTEGER NOT NULL DEFAULT 4096"),
        ("multiplexes", "timeout_no_diff", "INTEGER NOT NULL DEFAULT 60"),
        ("multiplexes", "sap", "BOOLEAN NOT NULL DEFAULT 0"),
        ("multiplexes", "scam_support", "BOOLEAN NOT NULL DEFAULT 0"),
        ("multiplexes", "softcam_id", "INTEGER"),
        ("multiplexes", "decsa_delay", "INTEGER NOT NULL DEFAULT 500000"),
        ("multiplexes", "send_delay", "INTEGER NOT NULL DEFAULT 1500000"),
        ("multiplexes", "dont_send_scrambled", "BOOLEAN NOT NULL DEFAULT 0"),
        ("multiplexes", "on_demand", "BOOLEAN NOT NULL DEFAULT 0"),
        ("multiplexes", "on_demand_idle_seconds", "INTEGER NOT NULL DEFAULT 60"),
        ("channels", "custom_name", "VARCHAR(128) NOT NULL DEFAULT ''"),
        ("channels", "group_title", "VARCHAR(128) NOT NULL DEFAULT ''"),
        ("channels", "tvg_logo", "VARCHAR(512) NOT NULL DEFAULT ''"),
        ("channels", "sort_order", "INTEGER NOT NULL DEFAULT 0"),
        ("channels", "failover_enabled", "BOOLEAN NOT NULL DEFAULT 0"),
        ("channels", "backup_url", "VARCHAR(512) NOT NULL DEFAULT ''"),
        ("channels", "backup_urls", "TEXT NOT NULL DEFAULT '[]'"),
        ("channels", "failover_return_delay", "INTEGER NOT NULL DEFAULT 30"),
        ("channels", "failover_cc_threshold", "INTEGER NOT NULL DEFAULT 50"),
    ]
    with engine.begin() as conn:
        for table, column, col_def in migrations:
            rows = conn.execute(text(f"PRAGMA table_info({table})")).fetchall()
            existing_cols = {row[1] for row in rows}
            if existing_cols and column not in existing_cols:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {col_def}"))


def init_db() -> None:
    """Create tables, run idempotent schema migrations, and ensure default admin user exists."""
    from app import models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    _run_sqlite_migrations()

    db = SessionLocal()
    try:
        admin = (
            db.query(models.User)
            .filter(models.User.username == settings.DEFAULT_ADMIN_USER)
            .first()
        )
        if not admin:
            pw_hash = bcrypt.hashpw(
                settings.DEFAULT_ADMIN_PASSWORD.encode("utf-8"),
                bcrypt.gensalt(),
            ).decode("utf-8")
            db.add(
                models.User(
                    username=settings.DEFAULT_ADMIN_USER,
                    password_hash=pw_hash,
                    role="admin",
                    is_active=True,
                )
            )
            db.commit()
    finally:
        db.close()

"""Encrypted database connection (SQLite + SQLCipher) via SQLAlchemy.

The whole database file is encrypted at rest with SQLCipher. We drive it through
the `sqlcipher3` DBAPI and apply the encryption key on every new connection with
`PRAGMA key`. We deliberately refuse to run without a key rather than silently
falling back to an unencrypted database — encryption at rest is a hard constraint.
"""

from __future__ import annotations

import os
from pathlib import Path

import sqlcipher3  # SQLCipher-backed, sqlite3-compatible DBAPI
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    """Declarative base for all ORM models (tables added in later phases)."""


def _resolve_db_path() -> str:
    settings = get_settings()
    db_path = Path(settings.database_path)
    # Ensure the parent directory (e.g. ./data) exists before SQLCipher opens it.
    db_path.parent.mkdir(parents=True, exist_ok=True)
    return str(db_path)


def _build_engine() -> Engine:
    settings = get_settings()
    key = settings.db_encryption_key
    if not key:
        # Fail loud: an empty key would create/open an UNENCRYPTED database,
        # silently breaking the encryption-at-rest guarantee.
        raise RuntimeError(
            "DB_ENCRYPTION_KEY is not set. Refusing to open the database "
            "unencrypted. Set it in your .env (see .env.example)."
        )

    db_path = _resolve_db_path()
    # `module=sqlcipher3.dbapi2` swaps the stdlib sqlite3 driver for the
    # SQLCipher one while keeping the standard SQLAlchemy sqlite dialect.
    engine = create_engine(
        f"sqlite:///{db_path}",
        module=sqlcipher3.dbapi2,
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _apply_encryption_key(dbapi_connection, _connection_record):
        # PRAGMA key cannot use bound parameters, so we format the passphrase in.
        # The key comes from our own .env (a random token), not user input; we
        # still double single-quotes defensively to keep the statement valid.
        escaped = key.replace("'", "''")
        cursor = dbapi_connection.cursor()
        cursor.execute(f"PRAGMA key = '{escaped}'")
        cursor.execute("PRAGMA foreign_keys = ON")
        cursor.close()

    return engine


engine: Engine = _build_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)


def verify_encryption() -> str:
    """Confirm the connection is genuinely SQLCipher-encrypted.

    Returns the SQLCipher cipher version (e.g. "4.6.1 ..."). Raises if the
    driver in use is plain SQLite (empty cipher version) — which would mean the
    database is not actually encrypted.
    """
    with engine.connect() as conn:
        version = conn.execute(text("PRAGMA cipher_version")).scalar()
        if not version:
            raise RuntimeError(
                "PRAGMA cipher_version returned empty — the database is NOT "
                "encrypted with SQLCipher. Aborting."
            )
        # A keyed read proves the passphrase actually decrypts the file.
        conn.execute(text("SELECT count(*) FROM sqlite_master"))
        return str(version)


def get_db():
    """FastAPI dependency that yields a scoped session and always closes it."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

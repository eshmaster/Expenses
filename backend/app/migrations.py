"""Lightweight, in-code schema migrations.

create_all() creates missing tables but never ALTERs existing ones. For a
single-user app this tiny helper is enough to add new columns to tables that
already exist in a user's database, so we avoid an extra dependency for now.

STOPGAP: if schema changes get more involved, replace this with Alembic.
"""

from __future__ import annotations

from sqlalchemy import inspect, text

from app.db import engine


def run_lightweight_migrations() -> None:
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())

    if "email_messages" in tables:
        cols = {c["name"] for c in inspector.get_columns("email_messages")}
        with engine.begin() as conn:
            if "parse_status" not in cols:
                conn.execute(
                    text(
                        "ALTER TABLE email_messages "
                        "ADD COLUMN parse_status VARCHAR(16) DEFAULT 'pending'"
                    )
                )
                # Carry over the old boolean 'processed' flag if it existed.
                if "processed" in cols:
                    conn.execute(
                        text(
                            "UPDATE email_messages SET parse_status='parsed' "
                            "WHERE processed=1"
                        )
                    )
            # Drop the obsolete 'processed' column the model no longer populates.
            # Left behind it would fail NOT NULL on every new insert.
            if "processed" in cols:
                conn.execute(text("ALTER TABLE email_messages DROP COLUMN processed"))

    if "transactions" in tables:
        cols = {c["name"] for c in inspector.get_columns("transactions")}
        with engine.begin() as conn:
            if "duplicate_of_id" not in cols:
                conn.execute(
                    text("ALTER TABLE transactions ADD COLUMN duplicate_of_id INTEGER")
                )
            if "reviewed" not in cols:
                conn.execute(
                    text("ALTER TABLE transactions ADD COLUMN reviewed BOOLEAN DEFAULT 0")
                )
            if "amount_base" not in cols:
                conn.execute(
                    text("ALTER TABLE transactions ADD COLUMN amount_base NUMERIC")
                )

    # Columns added since, as (table, column, definition).
    added = [
        ("email_messages", "parser_version", "INTEGER DEFAULT 0"),
        ("transactions", "user_edited", "BOOLEAN DEFAULT 0"),
        ("oauth_credentials", "needs_reconnect", "BOOLEAN DEFAULT 0"),
        ("oauth_credentials", "sync_left", "INTEGER DEFAULT 0"),
        ("oauth_credentials", "sync_months", "INTEGER DEFAULT 0"),
    ]
    for table, column, definition in added:
        if table in tables and column not in {c["name"] for c in inspector.get_columns(table)}:
            with engine.begin() as conn:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {definition}"))

"""ORM models.

Phase 2 introduces two tables:
  - OAuthCredential: the single Gmail connection, with the token encrypted.
  - EmailMessage: a record that a Gmail message was fetched. We store only the
    message id + a few headers (From/Subject/Date) for display and later parsing
    routing — NEVER the email body (constraint #5: don't store raw bodies).
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    LargeBinary,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class OAuthCredential(Base):
    __tablename__ = "oauth_credentials"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Single-user app: one row per provider. "google" is the only one for now.
    provider: Mapped[str] = mapped_column(String(32), unique=True, default="google")
    email_address: Mapped[str | None] = mapped_column(String(320), nullable=True)
    # Space-separated granted scopes, kept in cleartext for visibility/audit so
    # it's obvious the connection is read-only. (The token itself is encrypted.)
    scopes: Mapped[str] = mapped_column(Text, default="")
    # Fernet-encrypted Google credentials JSON (token + refresh_token + metadata).
    encrypted_token: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class EmailMessage(Base):
    __tablename__ = "email_messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Gmail's stable message id — the basis for idempotent ingestion.
    gmail_message_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    thread_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    from_address: Mapped[str | None] = mapped_column(String(512), nullable=True)
    subject: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    internal_date: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Marked True once a later phase parses it into a transaction. False = just
    # fetched. NOTE: no body/snippet column on purpose (constraint #5).
    processed: Mapped[bool] = mapped_column(Boolean, default=False)
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

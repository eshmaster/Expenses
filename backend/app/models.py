"""ORM models.

Phase 2 introduces two tables:
  - OAuthCredential: the single Gmail connection, with the token encrypted.
  - EmailMessage: a record that a Gmail message was fetched. We store only the
    message id + a few headers (From/Subject/Date) for display and later parsing
    routing — NEVER the email body (constraint #5: don't store raw bodies).
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

# parse_status values for EmailMessage.
PARSE_PENDING = "pending"  # fetched, not yet parsed
PARSE_PARSED = "parsed"  # a parser (rule or LLM) produced a transaction
PARSE_UNMATCHED = "unmatched"  # no rule matched -> candidate for the LLM (Phase 5)
PARSE_ERROR = "error"  # parsing raised; left for retry/inspection
PARSE_LLM_SKIPPED = "llm_skipped"  # LLM judged it not a transaction
PARSE_LLM_ERROR = "llm_error"  # LLM call/parse failed; retryable
PARSE_IGNORED = "ignored"  # understood, and not a purchase (promo, statement...)
PARSE_DELETED = "deleted"  # the user deleted its transaction; never recreate it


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
    # Google rejected the token (expired/revoked); the user must sign in again.
    needs_reconnect: Mapped[bool] = mapped_column(Boolean, default=False)
    # An unfinished sync: emails still to read, and how many months it covers.
    sync_left: Mapped[int] = mapped_column(Integer, default=0)
    sync_months: Mapped[int] = mapped_column(Integer, default=0)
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
    # Parsing lifecycle (see PARSE_* constants). NOTE: no body/snippet column on
    # purpose — bodies are fetched at parse time and discarded (constraint #5).
    parse_status: Mapped[str] = mapped_column(String(16), default=PARSE_PENDING)
    # Rules version that last read this email; older ones are re-read on sync.
    parser_version: Mapped[int] = mapped_column(default=0)
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class FxRate(Base):
    """Cached FX rate: 1 unit of src_currency = rate_to_base units of MYR, on a
    given date. Avoids re-hitting the rate API for the same date/currency."""

    __tablename__ = "fx_rates"

    as_of: Mapped[str] = mapped_column(String(10), primary_key=True)  # YYYY-MM-DD
    src_currency: Mapped[str] = mapped_column(String(3), primary_key=True)
    rate_to_base: Mapped[Decimal] = mapped_column(Numeric(20, 8))


class AuditLog(Base):
    """Append-only record of financial-data actions (no PII, no values).

    Captures the audit trail required by the security spine: when, what action,
    and what was touched — never the sensitive contents themselves.
    """

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    ts: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    method: Mapped[str | None] = mapped_column(String(8), nullable=True)
    path: Mapped[str | None] = mapped_column(String(256), nullable=True)
    action: Mapped[str] = mapped_column(String(96))
    status_code: Mapped[int | None] = mapped_column(nullable=True)
    detail: Mapped[str | None] = mapped_column(String(512), nullable=True)


class Budget(Base):
    """A monthly spending limit for a category (base currency)."""

    __tablename__ = "budgets"

    category: Mapped[str] = mapped_column(String(64), primary_key=True)
    monthly_limit: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    currency: Mapped[str] = mapped_column(String(3), default="MYR")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class MerchantCategory(Base):
    """Learned merchant -> category mapping. Written whenever the user corrects a
    transaction's category, so future transactions for that merchant auto-apply
    it (categorization that learns from corrections)."""

    __tablename__ = "merchant_categories"

    # Normalized merchant name is the key.
    merchant: Mapped[str] = mapped_column(String(256), primary_key=True)
    category: Mapped[str] = mapped_column(String(64))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


# Where a transaction came from.
SOURCE_BANK_ALERT = "bank_alert"
SOURCE_RECEIPT = "receipt"  # LLM-parsed merchant receipt (Phase 5)
SOURCE_MANUAL = "manual"  # hand-entered (Phase 4)


class Transaction(Base):
    __tablename__ = "transactions"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Link back to the source email (idempotency anchor for email-derived rows).
    # Unique so re-parsing a message can never create a duplicate. NULL for
    # manual entries (SQLite treats multiple NULLs as distinct).
    gmail_message_id: Mapped[str | None] = mapped_column(
        String(64), unique=True, index=True, nullable=True
    )
    # Raw merchant string as seen, plus a normalized canonical name.
    merchant_raw: Mapped[str | None] = mapped_column(String(512), nullable=True)
    merchant: Mapped[str | None] = mapped_column(String(256), nullable=True, index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    currency: Mapped[str] = mapped_column(String(3), default="MYR")
    # "debit" (money out) or "credit" (money in).
    direction: Mapped[str] = mapped_column(String(8), default="debit")
    txn_date: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Last 4 of the card, when present. We store ONLY the last 4 (never the full
    # PAN); it's useful for reconciliation and is low-sensitivity.
    card_last4: Mapped[str | None] = mapped_column(String(4), nullable=True)
    category: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    source: Mapped[str] = mapped_column(String(16), default=SOURCE_BANK_ALERT)
    # 0..1 — rule matches are high; LLM/heuristic lower (drives the review queue).
    confidence: Mapped[float] = mapped_column(default=1.0)
    # Which rule template / LLM matched, for debugging/audit (no PII).
    parser: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Amount converted to the base currency (MYR) at the transaction-date FX rate.
    # NULL if currency is unsupported or conversion failed (then excluded from
    # base-currency totals). For MYR transactions this equals `amount`.
    amount_base: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    # Suspected duplicate of another transaction (bank alert + receipt for one
    # purchase). Set => excluded from dashboard totals until the user resolves it.
    duplicate_of_id: Mapped[int | None] = mapped_column(
        ForeignKey("transactions.id"), nullable=True
    )
    # User has confirmed/cleared this from the review queue.
    reviewed: Mapped[bool] = mapped_column(Boolean, default=False)
    # Corrected by hand: re-reading the email must not overwrite it.
    user_edited: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

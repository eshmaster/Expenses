"""Gmail fetch service — read-only.

Connects with the stored, encrypted OAuth credentials and pulls recent message
metadata. We deliberately request `format=metadata` so the Gmail API returns
only headers, never the message body (constraint #5). Ingestion is idempotent:
messages are keyed by Gmail's message id, and we skip ids we've already stored.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import (
    PARSE_ERROR,
    PARSE_LLM_ERROR,
    PARSE_LLM_SKIPPED,
    PARSE_PARSED,
    PARSE_PENDING,
    PARSE_UNMATCHED,
    SOURCE_RECEIPT,
    EmailMessage,
    OAuthCredential,
    Transaction,
)
from app.security import crypto
from app.services import fx, google_oauth, llm
from app.services.categorize import categorize
from app.services.parsing import bank_rules
from app.services.parsing.email_body import extract_plain_text
from app.services.parsing.merchant import normalize_merchant
from app.services.parsing.redact import redact
from app.services.reconcile import flag_if_duplicate

logger = logging.getLogger("expenses.gmail")

# Gmail's list endpoint caps a page at 500; we page in chunks up to the configured
# total so a 6-month backfill can span multiple pages.
GMAIL_PAGE_SIZE = 100

# Max emails the LLM fallback processes per click, so each run stays responsive
# (the UI reports how many remain and the user can run it again).
LLM_BATCH_LIMIT = 60


def get_connected_account(db: Session) -> OAuthCredential | None:
    return db.execute(
        select(OAuthCredential).where(OAuthCredential.provider == "google")
    ).scalar_one_or_none()


def _credentials_from_record(rec: OAuthCredential) -> Credentials:
    data = json.loads(crypto.decrypt(rec.encrypted_token))
    return Credentials.from_authorized_user_info(data, scopes=google_oauth.GMAIL_SCOPES)


def _save_credentials(
    db: Session, creds: Credentials, email: str | None = None
) -> OAuthCredential:
    rec = get_connected_account(db)
    encrypted = crypto.encrypt(creds.to_json())
    scopes = " ".join(creds.scopes or google_oauth.GMAIL_SCOPES)
    if rec is None:
        rec = OAuthCredential(
            provider="google",
            email_address=email,
            scopes=scopes,
            encrypted_token=encrypted,
        )
        db.add(rec)
    else:
        rec.encrypted_token = encrypted
        rec.scopes = scopes
        if email:
            rec.email_address = email
    db.commit()
    db.refresh(rec)
    return rec


def store_credentials_from_flow(db: Session, flow) -> OAuthCredential:
    """Persist credentials obtained from a completed OAuth flow (encrypted)."""
    creds = flow.credentials
    service = build("gmail", "v1", credentials=creds, cache_discovery=False)
    profile = service.users().getProfile(userId="me").execute()
    email = profile.get("emailAddress")
    logger.info("Gmail connected for %s (scopes=%s)", email, creds.scopes)
    return _save_credentials(db, creds, email=email)


def _build_service(db: Session):
    rec = get_connected_account(db)
    if rec is None:
        return None, None
    creds = _credentials_from_record(rec)
    # Refresh an expired access token and persist the refreshed credentials.
    if creds.expired and creds.refresh_token:
        creds.refresh(GoogleRequest())
        rec = _save_credentials(db, creds, email=rec.email_address)
    service = build("gmail", "v1", credentials=creds, cache_discovery=False)
    return service, rec


def disconnect(db: Session) -> bool:
    rec = get_connected_account(db)
    if rec is None:
        return False
    db.delete(rec)
    db.commit()
    return True


def _list_message_ids(service, query: str | None, max_total: int) -> list[str]:
    """Page through messages.list (newest first), honoring an optional search
    query, until we have max_total ids or run out of pages."""
    ids: list[str] = []
    page_token: str | None = None
    while len(ids) < max_total:
        resp = (
            service.users()
            .messages()
            .list(
                userId="me",
                q=query or None,
                maxResults=min(GMAIL_PAGE_SIZE, max_total - len(ids)),
                pageToken=page_token,
            )
            .execute()
        )
        ids.extend(m["id"] for m in resp.get("messages", []))
        page_token = resp.get("nextPageToken")
        if not page_token:
            break
    return ids[:max_total]


def sync_recent(db: Session, query: str | None = None) -> dict:
    """Fetch metadata for matching messages; store new ones idempotently.

    `query` overrides the configured Gmail search (e.g. a UI time range);
    when None, the configured default (time-bounded) is used.
    """
    service, rec = _build_service(db)
    if service is None:
        return {"connected": False, "fetched": 0, "new": 0}

    settings = get_settings()
    effective_query = query if query is not None else settings.gmail_fetch_query
    ids = _list_message_ids(service, effective_query, settings.gmail_fetch_max)

    new_count = 0
    for mid in ids:
        already = db.execute(
            select(EmailMessage.id).where(EmailMessage.gmail_message_id == mid)
        ).first()
        if already:
            continue  # idempotent: never re-insert a message we've seen

        # metadata format => headers only; the body is never transferred or stored.
        msg = (
            service.users()
            .messages()
            .get(
                userId="me",
                id=mid,
                format="metadata",
                metadataHeaders=["From", "Subject", "Date"],
            )
            .execute()
        )
        headers = {
            h["name"].lower(): h["value"]
            for h in msg.get("payload", {}).get("headers", [])
        }
        raw_internal = msg.get("internalDate")
        internal_dt = (
            datetime.fromtimestamp(int(raw_internal) / 1000, tz=timezone.utc)
            if raw_internal
            else None
        )
        db.add(
            EmailMessage(
                gmail_message_id=mid,
                thread_id=msg.get("threadId"),
                from_address=headers.get("from"),
                subject=headers.get("subject"),
                internal_date=internal_dt,
            )
        )
        new_count += 1

    db.commit()
    logger.info(
        "Gmail sync: %d fetched, %d new (account=%s)",
        len(ids),
        new_count,
        rec.email_address,
    )
    return {
        "connected": True,
        "email": rec.email_address,
        "fetched": len(ids),
        "new": new_count,
    }


def _fetch_body_text(service, gmail_message_id: str) -> str:
    """Fetch a message's full payload and return plain text. Caller discards it."""
    msg = (
        service.users()
        .messages()
        .get(userId="me", id=gmail_message_id, format="full")
        .execute()
    )
    return extract_plain_text(msg.get("payload", {}))


def parse_pending(db: Session) -> dict:
    """Rule-parse all messages still pending. Idempotent: only touches pending
    rows, and never creates a second transaction for the same message."""
    service, _rec = _build_service(db)
    if service is None:
        return {"connected": False, "parsed": 0, "unmatched": 0, "errors": 0, "created": 0}

    pending = (
        db.execute(select(EmailMessage).where(EmailMessage.parse_status == PARSE_PENDING))
        .scalars()
        .all()
    )
    parsed = unmatched = errors = created = 0

    for em in pending:
        try:
            body = _fetch_body_text(service, em.gmail_message_id)
            result = bank_rules.parse_transaction_email(
                em.from_address, em.subject, body, em.internal_date
            )
            # `body` falls out of scope here — never stored, never logged.
        except Exception:
            # Log the id only, never the content.
            logger.exception("Parse error for message %s", em.gmail_message_id)
            em.parse_status = PARSE_ERROR
            errors += 1
            continue

        if result is None:
            em.parse_status = PARSE_UNMATCHED
            unmatched += 1
            continue

        already = db.execute(
            select(Transaction.id).where(
                Transaction.gmail_message_id == em.gmail_message_id
            )
        ).first()
        if not already:
            # Receipt merchants come straight from the sender map (already
            # canonical); only normalize the free-text merchants from alerts.
            merchant = (
                result.merchant_raw
                if result.source == "receipt"
                else normalize_merchant(result.merchant_raw)
            )
            txn = Transaction(
                gmail_message_id=em.gmail_message_id,
                merchant_raw=result.merchant_raw,
                merchant=merchant,
                amount=result.amount,
                currency=result.currency,
                direction=result.direction,
                txn_date=result.txn_date,
                card_last4=result.card_last4,
                source=result.source,
                confidence=result.confidence,
                parser=result.parser,
                category=categorize(db, merchant, result.direction),
                amount_base=fx.to_base(db, result.amount, result.currency, result.txn_date),
            )
            db.add(txn)
            flag_if_duplicate(db, txn)  # reconcile against existing transactions
            created += 1
        em.parse_status = PARSE_PARSED
        parsed += 1

    db.commit()
    logger.info(
        "Parse: %d parsed, %d unmatched, %d errors, %d transactions created",
        parsed,
        unmatched,
        errors,
        created,
    )
    return {
        "connected": True,
        "parsed": parsed,
        "unmatched": unmatched,
        "errors": errors,
        "created": created,
    }


def parse_unmatched_with_llm(db: Session) -> dict:
    """Run the LLM fallback over messages the rules left unmatched.

    PII is redacted before the email text ever leaves the machine. Only
    UNMATCHED messages are processed (cost control); each is then moved to
    parsed / llm_skipped / llm_error so it isn't re-sent on the next run.
    """
    if not llm.is_configured():
        return {"configured": False, "parsed": 0, "skipped": 0, "errors": 0, "created": 0}

    service, rec = _build_service(db)
    if service is None:
        return {"connected": False, "parsed": 0, "skipped": 0, "errors": 0, "created": 0}

    account_names = [rec.email_address] if rec and rec.email_address else []

    # Retry previously errored messages too (e.g. a transient/quota failure).
    candidates = (
        db.execute(
            select(EmailMessage).where(
                EmailMessage.parse_status.in_([PARSE_UNMATCHED, PARSE_LLM_ERROR])
            )
        )
        .scalars()
        .all()
    )
    # Cap each run so a big backlog stays responsive; the UI re-runs for the rest.
    to_process = candidates[:LLM_BATCH_LIMIT]
    remaining = max(0, len(candidates) - len(to_process))

    parsed = skipped = errors = created = 0
    consecutive_errors = 0
    aborted = False

    for em in to_process:
        try:
            body = _fetch_body_text(service, em.gmail_message_id)
            # HARD CONSTRAINT: redact PII before the text reaches the LLM.
            redacted, summary = redact(body, names=account_names)
            if summary.total:
                logger.info(
                    "Redacted PII before LLM for %s: %s",
                    em.gmail_message_id,
                    summary.counts,  # counts only, never the values
                )
            call_ok, result = llm.extract(em.subject, redacted)
        except Exception:
            logger.exception("LLM parse error for %s", em.gmail_message_id)
            call_ok, result = False, None

        if not call_ok:
            # API call itself failed -> retryable; may be systemic (quota/key),
            # so it counts toward the early-abort guard.
            em.parse_status = PARSE_LLM_ERROR
            errors += 1
            consecutive_errors += 1
            if consecutive_errors >= 5 and created == 0 and parsed == 0:
                aborted = True
                break
            continue
        consecutive_errors = 0  # the call worked

        if result is None or not result.is_transaction or result.amount is None:
            # Call ok but not a usable transaction -> terminal skip (not retried).
            em.parse_status = PARSE_LLM_SKIPPED
            skipped += 1
            continue

        already = db.execute(
            select(Transaction.id).where(
                Transaction.gmail_message_id == em.gmail_message_id
            )
        ).first()
        if not already:
            merchant = normalize_merchant(result.merchant)
            txn_dt = (
                datetime.combine(result.date, datetime.min.time(), tzinfo=timezone.utc)
                if result.date
                else em.internal_date
            )
            txn = Transaction(
                gmail_message_id=em.gmail_message_id,
                merchant_raw=result.merchant,
                merchant=merchant,
                amount=result.amount,
                currency=result.currency,
                direction=result.direction,
                txn_date=txn_dt,
                source=SOURCE_RECEIPT,
                confidence=result.confidence,
                parser=f"llm:{get_settings().llm_provider}",
                category=result.category or categorize(db, merchant, result.direction),
                amount_base=fx.to_base(db, result.amount, result.currency, txn_dt),
            )
            db.add(txn)
            flag_if_duplicate(db, txn)
            created += 1
        em.parse_status = PARSE_PARSED
        parsed += 1

    db.commit()
    logger.info(
        "LLM parse: %d parsed, %d skipped, %d errors, %d created (aborted=%s)",
        parsed,
        skipped,
        errors,
        created,
        aborted,
    )
    return {
        "configured": True,
        "parsed": parsed,
        "skipped": skipped,
        "errors": errors,
        "created": created,
        "aborted": aborted,
        "remaining": remaining,
    }


def reset_all_email_parsing(db: Session) -> int:
    """Rebuild-from-scratch: delete all email-derived transactions and set every
    message back to pending. Manual entries (no gmail_message_id) are untouched.
    Used when the parser logic itself improves and we want a clean re-run."""
    db.execute(delete(Transaction).where(Transaction.gmail_message_id.isnot(None)))
    rows = db.execute(select(EmailMessage)).scalars().all()
    for em in rows:
        em.parse_status = PARSE_PENDING
    db.commit()
    return len(rows)


def reset_unparsed_to_pending(db: Session) -> int:
    """Move unmatched/error messages back to pending so an improved parser can
    retry them. Does not touch already-parsed messages."""
    rows = (
        db.execute(
            select(EmailMessage).where(
                EmailMessage.parse_status.in_([PARSE_UNMATCHED, PARSE_ERROR])
            )
        )
        .scalars()
        .all()
    )
    for em in rows:
        em.parse_status = PARSE_PENDING
    db.commit()
    return len(rows)


def list_messages(db: Session, limit: int = 50) -> list[EmailMessage]:
    return list(
        db.execute(
            select(EmailMessage)
            .order_by(EmailMessage.internal_date.desc().nullslast())
            .limit(limit)
        )
        .scalars()
        .all()
    )

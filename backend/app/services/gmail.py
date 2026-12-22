"""Gmail ingestion (read-only): list, read, parse, reconcile.

Email bodies exist only in memory while being parsed (constraint #5). Ingestion
is idempotent: each email is keyed by Gmail's message id. A sync works in small
steps so the UI can show progress, and picks up three kinds of work: emails not
seen before, ones that failed, and ones last read by an older parser version.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from decimal import Decimal

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import (
    PARSE_DELETED,
    PARSE_ERROR,
    PARSE_IGNORED,
    PARSE_LLM_ERROR,
    PARSE_LLM_SKIPPED,
    PARSE_PARSED,
    PARSE_PENDING,
    PARSE_UNMATCHED,
    EmailMessage,
    OAuthCredential,
    Transaction,
)
from app.security import crypto
from app.services import fx, google_oauth, llm
from app.services.categorize import categorize
from app.services.parsing import money
from app.services.parsing.bank_rules import (
    IGNORE,
    PARSER_VERSION,
    ParsedTransaction,
    parse_transaction_email,
)
from app.services.parsing.email_body import extract_plain_text
from app.services.parsing.merchant import normalize_merchant
from app.services.parsing.redact import account_name_variants, redact
from app.services.reconcile import reconcile
from app.services.timeutil import to_local

logger = logging.getLogger("expenses.gmail")

SYNC_STEP = 100  # emails read per request
READ_BATCH = 25  # emails per Gmail batch call (stays under its rate limit)
MAX_LISTED = 5000
LLM_STEP = 15
LLM_MAX_CHARS = 6000  # receipts put the total near the top; the rest is footer

# Full-text words found in emails about money. This filters on content, never on
# sender, so a shop we've never heard of still gets through; it just avoids
# downloading thousands of newsletters to reach a few months back.
_MONEY_WORDS = (
    "receipt resit invoice payment paid purchase transaction order refund charged "
    "debited subscription transaksi pembayaran bayar pesanan struk tagihan total"
)


class GmailAuthError(Exception):
    """Google no longer accepts the stored sign-in."""


def get_connected_account(db: Session) -> OAuthCredential | None:
    return db.execute(
        select(OAuthCredential).where(OAuthCredential.provider == "google")
    ).scalar_one_or_none()


def _save_credentials(db: Session, creds: Credentials, email: str | None = None) -> OAuthCredential:
    rec = get_connected_account(db)
    if rec is None:
        rec = OAuthCredential(provider="google")
        db.add(rec)
    rec.encrypted_token = crypto.encrypt(creds.to_json())
    rec.scopes = " ".join(creds.scopes or google_oauth.GMAIL_SCOPES)
    rec.email_address = email or rec.email_address
    rec.needs_reconnect = False
    db.commit()
    return rec


def store_credentials_from_flow(db: Session, flow) -> OAuthCredential:
    """Persist credentials obtained from a completed OAuth flow (encrypted)."""
    creds = flow.credentials
    service = build("gmail", "v1", credentials=creds, cache_discovery=False)
    profile = service.users().getProfile(userId="me").execute()
    return _save_credentials(db, creds, email=profile.get("emailAddress"))


def _open(db: Session):
    """(service, account), refreshing the access token if needed."""
    rec = get_connected_account(db)
    if rec is None:
        raise GmailAuthError("Gmail isn't connected.")
    creds = Credentials.from_authorized_user_info(
        json.loads(crypto.decrypt(rec.encrypted_token)), scopes=google_oauth.GMAIL_SCOPES
    )
    try:
        if not creds.valid:
            creds.refresh(GoogleRequest())
            _save_credentials(db, creds)
    except RefreshError as exc:
        # Usual cause: Google ends sign-ins after 7 days while the OAuth app is
        # in "Testing". Remember it, so the UI says so instead of "Connected".
        rec.needs_reconnect = True
        db.commit()
        raise GmailAuthError("Google signed you out. Reconnect Gmail to keep syncing.") from exc
    return build("gmail", "v1", credentials=creds, cache_discovery=False), rec


def disconnect(db: Session) -> bool:
    rec = get_connected_account(db)
    if rec is None:
        return False
    db.delete(rec)
    db.commit()
    return True


# --- reading ---------------------------------------------------------------

def _list_ids(service, query: str) -> list[str]:
    ids: list[str] = []
    token = None
    while len(ids) < MAX_LISTED:
        page = service.users().messages().list(
            userId="me", q=query, maxResults=500, pageToken=token
        ).execute()
        ids += [m["id"] for m in page.get("messages", [])]
        token = page.get("nextPageToken")
        if not token:
            break
    return ids


def _read(service, ids: list[str]) -> dict[str, dict | Exception]:
    """Full messages by id; an entry is the exception if that one failed."""
    out: dict[str, dict | Exception] = {}

    def done(request_id, response, exception):
        out[request_id] = exception or response

    for i in range(0, len(ids), READ_BATCH):
        batch = service.new_batch_http_request(callback=done)
        for mid in ids[i : i + READ_BATCH]:
            batch.add(service.users().messages().get(userId="me", id=mid, format="full"), request_id=mid)
        batch.execute()
    return out


def _fill_headers(em: EmailMessage, msg: dict) -> None:
    headers = {h["name"].lower(): h["value"] for h in msg.get("payload", {}).get("headers", [])}
    em.thread_id = msg.get("threadId")
    em.from_address = headers.get("from", "")[:512]
    em.subject = headers.get("subject", "")[:1024]
    if msg.get("internalDate"):
        em.internal_date = datetime.fromtimestamp(int(msg["internalDate"]) / 1000, tz=timezone.utc)


# --- storing results -------------------------------------------------------

def _existing(db: Session, em: EmailMessage) -> Transaction | None:
    return db.execute(
        select(Transaction).where(Transaction.gmail_message_id == em.gmail_message_id)
    ).scalar_one_or_none()


def unlink_and_delete(db: Session, txn: Transaction) -> None:
    """Delete, first freeing anything linked to it as a duplicate."""
    db.execute(update(Transaction).where(Transaction.duplicate_of_id == txn.id)
               .values(duplicate_of_id=None, reviewed=False))
    db.delete(txn)


def _store(db: Session, em: EmailMessage, p: ParsedTransaction) -> None:
    """Create the email's transaction, or repair the one an older parser made."""
    merchant = normalize_merchant(p.merchant_raw)
    values = {
        "merchant_raw": p.merchant_raw and p.merchant_raw[:512], "merchant": merchant,
        "amount": p.amount, "currency": p.currency, "direction": p.direction,
        "txn_date": p.txn_date, "card_last4": p.card_last4, "source": p.source,
        "confidence": p.confidence, "parser": p.parser,
        "category": categorize(db, merchant, p.direction, p.category),
        "amount_base": fx.to_base(db, p.amount, p.currency, p.txn_date),
    }
    txn = _existing(db, em)
    if txn is None:
        db.add(Transaction(gmail_message_id=em.gmail_message_id, **values))
    elif not txn.user_edited:
        for key, value in values.items():
            setattr(txn, key, value)
    em.parse_status = PARSE_PARSED


def _apply_rules(db: Session, em: EmailMessage, msg: dict) -> None:
    result = parse_transaction_email(
        em.from_address, em.subject, extract_plain_text(msg.get("payload", {})),
        to_local(em.internal_date) if em.internal_date else None,
    )
    if isinstance(result, ParsedTransaction):
        _store(db, em, result)
        return
    txn = _existing(db, em)
    if result is None and txn and (txn.parser or "").startswith("llm:"):
        em.parse_status = PARSE_PARSED  # rules don't know it, the LLM already did
        return
    if txn and not txn.user_edited:
        unlink_and_delete(db, txn)  # an older parser invented it
    em.parse_status = PARSE_IGNORED if result == IGNORE else PARSE_UNMATCHED


def sync_step(db: Session, months: int) -> dict:
    """Read the next batch of emails. Call until `remaining` is 0."""
    service, _ = _open(db)
    # "{a b c}" is Gmail's OR
    listed = _list_ids(service, f"newer_than:{months}m {{{_MONEY_WORDS}}}")
    known = {em.gmail_message_id: em for em in db.execute(select(EmailMessage)).scalars()}
    redo = [
        mid for mid, em in known.items()
        if em.parse_status != PARSE_DELETED
        and (em.parse_status in (PARSE_PENDING, PARSE_ERROR) or em.parser_version != PARSER_VERSION)
    ]
    work = [mid for mid in listed if mid not in known] + redo
    step = work[:SYNC_STEP]
    before = db.scalar(select(func.count(Transaction.id)))
    failed = 0

    for mid, msg in _read(service, step).items():
        em = known.get(mid)
        if em is None:
            em = EmailMessage(gmail_message_id=mid, parse_status=PARSE_PENDING)
            db.add(em)
        em.parser_version = PARSER_VERSION
        if isinstance(msg, Exception):
            gone = isinstance(msg, HttpError) and msg.resp.status == 404
            # Deleted from Gmail: keep what we know. Otherwise retry next sync.
            if not gone:
                em.parse_status = PARSE_ERROR
                failed += 1
            continue
        try:
            with db.begin_nested():
                _fill_headers(em, msg)
                _apply_rules(db, em, msg)
        except Exception:
            logger.exception("Parse error for message %s", mid)  # id only, never content
            em.parse_status = PARSE_ERROR
            failed += 1
    db.commit()
    fx.backfill_missing(db)
    reconcile(db)
    return {
        "processed": len(step), "failed": failed,
        # A step that only failed must not loop forever.
        "remaining": len(work) - len(step) if failed < len(step) or not step else 0,
        "created": db.scalar(select(func.count(Transaction.id))) - before,
        "for_ai": count_for_llm(db),
        "truncated": len(listed) >= MAX_LISTED,
    }


# --- LLM fallback ----------------------------------------------------------

_FOR_LLM = EmailMessage.parse_status.in_([PARSE_UNMATCHED, PARSE_LLM_ERROR])


def count_for_llm(db: Session) -> int:
    return db.scalar(select(func.count(EmailMessage.id)).where(_FOR_LLM))


def llm_step(db: Session) -> dict:
    """Send the next few emails the rules couldn't read to the LLM, redacted."""
    service, rec = _open(db)
    names = account_name_variants(rec.email_address, get_settings().user_full_name)
    # Unmatched before errored, so one bad email can't block the queue.
    queue = db.execute(
        select(EmailMessage).where(_FOR_LLM)
        .order_by(EmailMessage.parse_status.desc(), EmailMessage.internal_date.desc())
    ).scalars().all()
    by_id = {em.gmail_message_id: em for em in queue[:LLM_STEP]}
    created = skipped = failed = 0

    for mid, msg in _read(service, list(by_id)).items():
        em = by_id[mid]
        if isinstance(msg, Exception):
            em.parse_status = PARSE_LLM_ERROR
            failed += 1
            continue
        # HARD CONSTRAINT #3: everything sent, the subject included, is redacted.
        text = f"Subject: {em.subject}\n\n{extract_plain_text(msg.get('payload', {}))}"
        safe, summary = redact(text, names=names)
        logger.info("Redacted before LLM for %s: %s", mid, summary.counts)  # counts only
        ok, result = llm.extract(safe[:LLM_MAX_CHARS])
        if not ok:
            em.parse_status = PARSE_LLM_ERROR
            failed += 1
            if failed >= 3 and not created and not skipped:
                break  # no quota or bad key: don't burn through the queue
            continue
        # Trust, but verify: the amount must literally appear in the email.
        if (result is None or not result.is_transaction or not result.amount
                or Decimal(result.amount) not in money.amounts_in(text)):
            em.parse_status = PARSE_LLM_SKIPPED
            skipped += 1
            continue
        received = to_local(em.internal_date)
        when = received
        if result.date and abs((result.date - received.date()).days) <= 5:
            when = datetime.combine(result.date, datetime.min.time(), tzinfo=timezone.utc)
        _store(db, em, ParsedTransaction(
            amount=result.amount, currency=result.currency, direction=result.direction,
            merchant_raw=result.merchant, txn_date=when, card_last4=None,
            confidence=min(result.confidence, 0.9), parser=f"llm:{get_settings().llm_provider}",
            category=result.category,
        ))
        created += 1
    db.commit()
    reconcile(db)
    stopped = failed > 0 and not created and not skipped
    return {"created": created, "skipped": skipped, "failed": failed, "stopped": stopped,
            "remaining": 0 if stopped else count_for_llm(db)}


def last_synced(db: Session) -> datetime | None:
    return db.scalar(select(func.max(EmailMessage.fetched_at)))


def outdated_count(db: Session) -> int:
    """Emails a newer parser still has to re-read."""
    return db.scalar(select(func.count(EmailMessage.id)).where(
        EmailMessage.parse_status != PARSE_DELETED,
        or_(EmailMessage.parser_version != PARSER_VERSION, EmailMessage.parser_version.is_(None)),
    ))

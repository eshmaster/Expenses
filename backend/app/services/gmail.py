"""Gmail ingestion (read-only): list, read, parse, reconcile.

Email bodies exist only in memory while being parsed (constraint #5). Ingestion
is idempotent: each email is keyed by Gmail's message id. A sync works in small
steps so the UI can show progress, and picks up three kinds of work: emails not
seen before, ones that failed, and ones last read by an older parser version.
"""

from __future__ import annotations

import json
import logging
import math
import time
from collections import deque
from datetime import datetime, timedelta, timezone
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
from app.services.timeutil import as_utc, to_local

logger = logging.getLogger("expenses.gmail")

SYNC_STEP = 25  # emails read per request
READ_BATCH = 25  # emails per Gmail batch call
LISTING_TTL = 900  # seconds one search result is reused across steps

# Gmail allows 6,000 units per user per minute and a full message costs 60, so
# about 100 emails a minute. Stay a little under: rejected calls count as well.
# https://developers.google.com/workspace/gmail/api/reference/quota
UNITS_PER_MINUTE = 5400
UNITS_PER_READ = 60
MAX_LISTED = 5000
LLM_STEP = 15
LLM_MAX_CHARS = 6000  # receipts put the total near the top; the rest is footer

# Full-text words found in emails about money. This filters on content, never on
# sender, so a shop we've never heard of still gets through; it just avoids
# downloading thousands of newsletters to reach a few months back. The query also
# leaves out Gmail's Promotions tab: a third of the mail, and no payments in it.
_MONEY_WORDS = (
    "receipt resit invoice payment paid purchase transaction order refund charged "
    "debited subscription transaksi pembayaran bayar pesanan struk tagihan total "
    # Maybank's "You've received money" uses none of the words above.
    '"received money" "fund transfer" credited transferred'
)


class _Quota:
    """Sliding one-minute budget of Gmail quota units (in memory, one process)."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._used: deque[tuple[float, int]] = deque()
        self._blocked_until = 0.0

    def wait_for(self, units: int) -> int:
        """0 and book the units if they fit now, else seconds until they will."""
        now = time.monotonic()
        while self._used and now - self._used[0][0] >= 60:
            self._used.popleft()
        free_at = max(now, self._blocked_until)
        spare = UNITS_PER_MINUTE - sum(u for _, u in self._used)
        for when, used in self._used:
            if spare >= units:
                break
            spare += used
            free_at = max(free_at, when + 60)
        if free_at > now:
            return math.ceil(free_at - now)
        self._used.append((now, units))
        return 0

    def block(self) -> int:
        """Google said no (something else may share the quota): back off."""
        self._blocked_until = time.monotonic() + 30
        return 30


quota = _Quota()
_listings: dict[int, tuple[float, list[str]]] = {}  # months -> (when, message ids)


def _rate_limited(exc: object) -> bool:
    return isinstance(exc, HttpError) and (
        exc.resp.status == 429 or (exc.resp.status == 403 and b"ateLimitExceeded" in exc.content))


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
    _listings.clear()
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
        "category": categorize(db, merchant, p.category),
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


def _drop_unlisted(db: Session, known: dict[str, EmailMessage], listed: set[str], months: int) -> None:
    """Settle emails the search no longer returns (promotions read before they
    were left out), so they are neither re-read nor offered to the LLM. Ones
    that produced a transaction are still re-read, in case it needs repairing."""
    start = datetime.now(timezone.utc) - timedelta(days=30 * months - 3)
    with_txn = set(db.scalars(select(Transaction.gmail_message_id)))
    for mid, em in known.items():
        if mid in listed or mid in with_txn or em.parse_status == PARSE_DELETED:
            continue
        if em.internal_date is None or as_utc(em.internal_date) >= start:
            em.parse_status, em.parser_version = PARSE_IGNORED, PARSER_VERSION


def _waiting(remaining: int, wait: int, db: Session) -> dict:
    return {"processed": 0, "failed": 0, "created": 0, "remaining": remaining, "wait": wait,
            "for_ai": count_for_llm(db), "truncated": False}


def sync_step(db: Session, months: int) -> dict:
    """Read the next batch of emails. Call until `remaining` is 0, pausing for
    `wait` seconds whenever it is set (Google's per-minute limit)."""
    service, rec = _open(db)
    if months not in _listings or time.monotonic() - _listings[months][0] > LISTING_TTL:
        try:
            # "{a b c}" is Gmail's OR
            ids = _list_ids(service, f"newer_than:{months}m -category:promotions {{{_MONEY_WORDS}}}")
        except HttpError as exc:
            if not _rate_limited(exc):
                raise
            return _waiting(rec.sync_left or 1, quota.block(), db)
        _listings[months] = (time.monotonic(), ids)
    listed = _listings[months][1]

    known = {em.gmail_message_id: em for em in db.execute(select(EmailMessage)).scalars()}
    _drop_unlisted(db, known, set(listed), months)
    redo = [mid for mid, em in known.items()
            if em.parse_status != PARSE_DELETED and em.parser_version != PARSER_VERSION]
    # Last, so an email that keeps failing can't hold up the others.
    retry = [mid for mid, em in known.items()
             if em.parse_status in (PARSE_PENDING, PARSE_ERROR) and em.parser_version == PARSER_VERSION]
    work = [mid for mid in listed if mid not in known] + redo + retry
    step = work[:SYNC_STEP]
    if step and (wait := quota.wait_for(len(step) * UNITS_PER_READ)):
        return _waiting(len(work), wait, db)

    before = db.scalar(select(func.count(Transaction.id)))
    failed = postponed = 0
    for mid, msg in _read(service, step).items():
        if _rate_limited(msg):
            postponed += 1  # untouched, so the next step picks it up again
            continue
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
            elif em.parse_status in (PARSE_PENDING, PARSE_ERROR):
                em.parse_status = PARSE_IGNORED
            continue
        try:
            with db.begin_nested():
                _fill_headers(em, msg)
                _apply_rules(db, em, msg)
        except Exception:
            logger.exception("Parse error for message %s", mid)  # id only, never content
            em.parse_status = PARSE_ERROR
            failed += 1

    processed = len(step) - postponed
    # A step that only failed must not loop forever.
    remaining = 0 if step and failed == len(step) else len(work) - processed
    # Remember an unfinished sync, so the UI can say which totals are partial.
    # A shorter sync in between doesn't clear a longer unfinished one.
    if not rec.sync_left or months >= rec.sync_months:
        rec.sync_left, rec.sync_months = remaining, months
    if not remaining:
        _listings.pop(months, None)
    db.commit()
    fx.backfill_missing(db)
    reconcile(db)
    return {
        "processed": processed, "failed": failed, "remaining": remaining,
        "wait": quota.block() if postponed else 0,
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
    created = skipped = failed = postponed = 0
    if by_id and (wait := quota.wait_for(len(by_id) * UNITS_PER_READ)):
        return {"created": 0, "skipped": 0, "failed": 0, "stopped": False,
                "remaining": len(queue), "wait": wait}

    for mid, msg in _read(service, list(by_id)).items():
        em = by_id[mid]
        if _rate_limited(msg):
            postponed += 1
            continue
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
            "remaining": 0 if stopped else count_for_llm(db), "wait": quota.block() if postponed else 0}


def last_synced(db: Session) -> datetime | None:
    return db.scalar(select(func.max(EmailMessage.fetched_at)))


def outdated_count(db: Session) -> int:
    """Emails a newer parser still has to re-read."""
    return db.scalar(select(func.count(EmailMessage.id)).where(
        EmailMessage.parse_status != PARSE_DELETED,
        or_(EmailMessage.parser_version != PARSER_VERSION, EmailMessage.parser_version.is_(None)),
    ))

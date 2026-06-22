"""Gmail sync + parse endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.services import gmail as gmail_service
from app.services import llm

router = APIRouter(prefix="/api/gmail", tags=["gmail"])


@router.get("/llm-status")
def llm_status():
    """Whether the LLM fallback is usable (provider + API key configured)."""
    return {"configured": llm.is_configured(), "provider": get_settings().llm_provider}


@router.post("/parse-llm")
def parse_llm(db: Session = Depends(get_db)):
    """Run the LLM fallback over rule-unmatched messages (PII redacted first)."""
    return gmail_service.parse_unmatched_with_llm(db)


@router.post("/sync")
def sync(
    months: int | None = Query(default=None, ge=1, le=60),
    db: Session = Depends(get_db),
):
    """Fetch matching message metadata, then rule-parse anything pending.

    One click = fetch + parse. Both halves are idempotent. `months` overrides
    the time window (newer_than:Nm); omit it to use the configured default.
    """
    query = f"newer_than:{months}m" if months else None
    fetch_result = gmail_service.sync_recent(db, query=query)
    if not fetch_result.get("connected"):
        return fetch_result
    parse_result = gmail_service.parse_pending(db)
    return {**fetch_result, **{k: parse_result[k] for k in ("parsed", "unmatched", "errors", "created")}}


@router.post("/reparse")
def reparse(full: bool = False, db: Session = Depends(get_db)):
    """Re-run the parser. By default only retries unmatched/errored messages.
    With full=true, deletes email-derived transactions and re-parses everything
    (use after the parser logic improves)."""
    if full:
        reset = gmail_service.reset_all_email_parsing(db)
    else:
        reset = gmail_service.reset_unparsed_to_pending(db)
    result = gmail_service.parse_pending(db)
    return {"reset_to_pending": reset, "full": full, **result}


@router.get("/messages")
def messages(db: Session = Depends(get_db)):
    rows = gmail_service.list_messages(db)
    return [
        {
            "id": r.gmail_message_id,
            "from": r.from_address,
            "subject": r.subject,
            "date": r.internal_date.isoformat() if r.internal_date else None,
            "parse_status": r.parse_status,
        }
        for r in rows
    ]

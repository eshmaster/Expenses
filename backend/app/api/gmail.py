"""Gmail sync + parse endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.services import gmail as gmail_service

router = APIRouter(prefix="/api/gmail", tags=["gmail"])


@router.post("/sync")
def sync(db: Session = Depends(get_db)):
    """Fetch recent message metadata, then rule-parse anything pending.

    One click = fetch + parse. Both halves are idempotent.
    """
    fetch_result = gmail_service.sync_recent(db)
    if not fetch_result.get("connected"):
        return fetch_result
    parse_result = gmail_service.parse_pending(db)
    return {**fetch_result, **{k: parse_result[k] for k in ("parsed", "unmatched", "errors", "created")}}


@router.post("/reparse")
def reparse(db: Session = Depends(get_db)):
    """Re-run the parser over previously unmatched/errored messages (for tuning)."""
    reset = gmail_service.reset_unparsed_to_pending(db)
    result = gmail_service.parse_pending(db)
    return {"reset_to_pending": reset, **result}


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

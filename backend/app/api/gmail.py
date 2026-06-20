"""Gmail sync + fetched-message listing endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.services import gmail as gmail_service

router = APIRouter(prefix="/api/gmail", tags=["gmail"])


@router.post("/sync")
def sync(db: Session = Depends(get_db)):
    """Pull metadata for recent messages and store any new ones (idempotent)."""
    return gmail_service.sync_recent(db)


@router.get("/messages")
def messages(db: Session = Depends(get_db)):
    rows = gmail_service.list_messages(db)
    return [
        {
            "id": r.gmail_message_id,
            "from": r.from_address,
            "subject": r.subject,
            "date": r.internal_date.isoformat() if r.internal_date else None,
            "processed": r.processed,
        }
        for r in rows
    ]

"""Gmail sync and AI-fallback endpoints. Both work in steps: the client calls
again until `remaining` is 0, so progress is visible and no request runs long."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from googleapiclient.errors import HttpError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.services import gmail as gmail_service
from app.services import llm

router = APIRouter(prefix="/api/gmail", tags=["gmail"])


@router.get("/status")
def status(db: Session = Depends(get_db)):
    last = gmail_service.last_synced(db)
    account = gmail_service.get_connected_account(db)
    return {
        "ai_configured": llm.is_configured(),
        "ai_provider": get_settings().llm_provider,
        "for_ai": gmail_service.count_for_llm(db),
        "outdated": gmail_service.outdated_count(db),
        "sync_left": account.sync_left if account else 0,
        "sync_months": account.sync_months if account else 0,
        "last_new_email": last.isoformat() + "Z" if last else None,
    }


@router.post("/sync")
def sync(months: int = Query(default=6, ge=1, le=24), db: Session = Depends(get_db)):
    """Read and parse the next batch of emails (rules only, nothing leaves here)."""
    try:
        return gmail_service.sync_step(db, months)
    except gmail_service.GmailAuthError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except HttpError as exc:
        raise HTTPException(status_code=502, detail="Gmail isn't responding properly. Try again in a few minutes.") from exc


@router.post("/parse-llm")
def parse_llm(db: Session = Depends(get_db)):
    """Send the next few unrecognized emails to the LLM, PII redacted."""
    if not llm.is_configured():
        raise HTTPException(status_code=409, detail="Add an LLM API key to .env first.")
    try:
        return gmail_service.llm_step(db)
    except gmail_service.GmailAuthError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except HttpError as exc:
        raise HTTPException(status_code=502, detail="Gmail isn't responding properly. Try again in a few minutes.") from exc

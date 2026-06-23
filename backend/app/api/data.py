"""Audit log viewer + the /data/delete wipe flow."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import (
    Budget,
    EmailMessage,
    MerchantCategory,
    OAuthCredential,
    Transaction,
)
from app.schemas import DataDeleteRequest
from app.services import audit, fx

router = APIRouter(prefix="/api", tags=["data"])


@router.post("/fx/backfill")
def fx_backfill(db: Session = Depends(get_db)):
    """Compute the MYR conversion for any transactions missing one."""
    return fx.backfill_missing(db)


@router.get("/audit")
def audit_log(db: Session = Depends(get_db)):
    rows = audit.recent(db)
    return [
        {
            "id": r.id,
            "ts": r.ts.isoformat() if r.ts else None,
            "action": r.action,
            "method": r.method,
            "path": r.path,
            "status_code": r.status_code,
            "detail": r.detail,
        }
        for r in rows
    ]


@router.post("/data/delete")
def delete_all_data(payload: DataDeleteRequest, db: Session = Depends(get_db)):
    """Wipe all stored financial data and disconnect Gmail. Irreversible.

    The audit log itself is preserved (it holds no financial values), and the
    deletion is recorded there.
    """
    if payload.confirm != "DELETE":
        raise HTTPException(status_code=400, detail='Send {"confirm": "DELETE"} to proceed.')

    counts = {
        "transactions": db.query(Transaction).count(),
        "email_messages": db.query(EmailMessage).count(),
        "merchant_categories": db.query(MerchantCategory).count(),
        "budgets": db.query(Budget).count(),
        "oauth_credentials": db.query(OAuthCredential).count(),
    }
    # Transactions first (self-referential FK), then the rest.
    db.execute(delete(Transaction))
    db.execute(delete(EmailMessage))
    db.execute(delete(MerchantCategory))
    db.execute(delete(Budget))
    db.execute(delete(OAuthCredential))
    db.commit()

    audit.record(db, action="data.delete_all", detail=str(counts))
    return {"deleted": True, "counts": counts}

"""Transaction listing endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Transaction

router = APIRouter(prefix="/api/transactions", tags=["transactions"])


@router.get("")
def list_transactions(db: Session = Depends(get_db)):
    rows = (
        db.execute(select(Transaction).order_by(Transaction.txn_date.desc().nullslast()))
        .scalars()
        .all()
    )
    return [
        {
            "id": t.id,
            "merchant": t.merchant or t.merchant_raw,
            "merchant_raw": t.merchant_raw,
            # amount as string to preserve exact decimal precision on the wire.
            "amount": str(t.amount),
            "currency": t.currency,
            "direction": t.direction,
            "date": t.txn_date.isoformat() if t.txn_date else None,
            "card_last4": t.card_last4,
            "category": t.category,
            "source": t.source,
            "confidence": t.confidence,
            "parser": t.parser,
        }
        for t in rows
    ]

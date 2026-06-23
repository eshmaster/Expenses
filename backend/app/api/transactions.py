"""Transaction endpoints: list, manual create, correct/update, delete."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import SOURCE_MANUAL, Transaction
from app.schemas import TransactionCreate, TransactionUpdate
from app.services import fx
from app.services.categorize import categorize, learn

router = APIRouter(prefix="/api/transactions", tags=["transactions"])


def _needs_review(t: Transaction) -> bool:
    threshold = get_settings().llm_review_threshold
    return (not t.reviewed) and (t.confidence < threshold or t.duplicate_of_id is not None)


def _serialize(t: Transaction) -> dict:
    return {
        "id": t.id,
        "merchant": t.merchant or t.merchant_raw,
        "merchant_raw": t.merchant_raw,
        "amount": str(t.amount),  # string preserves exact decimal precision
        "amount_base": str(t.amount_base) if t.amount_base is not None else None,
        "currency": t.currency,
        "direction": t.direction,
        "date": t.txn_date.isoformat() if t.txn_date else None,
        "card_last4": t.card_last4,
        "category": t.category,
        "source": t.source,
        "confidence": t.confidence,
        "parser": t.parser,
        "duplicate_of_id": t.duplicate_of_id,
        "reviewed": t.reviewed,
        "needs_review": _needs_review(t),
    }


@router.get("")
def list_transactions(db: Session = Depends(get_db)):
    rows = (
        db.execute(select(Transaction).order_by(Transaction.txn_date.desc().nullslast()))
        .scalars()
        .all()
    )
    return [_serialize(t) for t in rows]


@router.get("/review")
def review_queue(db: Session = Depends(get_db)):
    """Low-confidence and suspected-duplicate transactions awaiting confirmation."""
    rows = (
        db.execute(select(Transaction).order_by(Transaction.txn_date.desc().nullslast()))
        .scalars()
        .all()
    )
    return [_serialize(t) for t in rows if _needs_review(t)]


@router.post("", status_code=201)
def create_transaction(payload: TransactionCreate, db: Session = Depends(get_db)):
    merchant = payload.merchant.strip()
    category = payload.category or categorize(db, merchant, payload.direction)
    txn_date = payload.date or datetime.now(timezone.utc)
    txn = Transaction(
        gmail_message_id=None,  # manual entries aren't tied to an email
        merchant_raw=merchant,
        merchant=merchant,
        amount=payload.amount,
        currency=payload.currency,
        direction=payload.direction,
        txn_date=txn_date,
        source=SOURCE_MANUAL,
        confidence=1.0,  # the user entered it
        parser="manual",
        category=category,
        amount_base=fx.to_base(db, payload.amount, payload.currency, txn_date),
    )
    # If the user explicitly chose a category, remember it for this merchant.
    if payload.category:
        learn(db, merchant, payload.category)
    db.add(txn)
    db.commit()
    db.refresh(txn)
    return _serialize(txn)


@router.patch("/{txn_id}")
def update_transaction(
    txn_id: int, payload: TransactionUpdate, db: Session = Depends(get_db)
):
    txn = db.get(Transaction, txn_id)
    if txn is None:
        raise HTTPException(status_code=404, detail="Transaction not found")

    if payload.merchant is not None:
        txn.merchant = payload.merchant.strip()
    if payload.amount is not None:
        txn.amount = payload.amount
    if payload.currency is not None:
        txn.currency = payload.currency
    if payload.direction is not None:
        txn.direction = payload.direction
    if payload.date is not None:
        txn.txn_date = payload.date
    # Recompute the MYR conversion if any amount-affecting field changed.
    if payload.amount is not None or payload.currency is not None or payload.date is not None:
        txn.amount_base = fx.to_base(db, txn.amount, txn.currency, txn.txn_date)

    if payload.category is not None:
        txn.category = payload.category
        # Learn from the correction and apply it to this merchant's other rows so
        # the dashboard reflects the user's intent everywhere immediately.
        if txn.merchant:
            learn(db, txn.merchant, payload.category)
            siblings = (
                db.execute(select(Transaction).where(Transaction.merchant == txn.merchant))
                .scalars()
                .all()
            )
            for s in siblings:
                s.category = payload.category

    # "Keep both": clear the suspected-duplicate link so it counts again.
    if payload.is_duplicate is False:
        txn.duplicate_of_id = None
    if payload.reviewed is not None:
        txn.reviewed = payload.reviewed

    db.commit()
    db.refresh(txn)
    return _serialize(txn)


@router.delete("/{txn_id}", status_code=204)
def delete_transaction(txn_id: int, db: Session = Depends(get_db)):
    txn = db.get(Transaction, txn_id)
    if txn is None:
        raise HTTPException(status_code=404, detail="Transaction not found")
    db.delete(txn)
    db.commit()

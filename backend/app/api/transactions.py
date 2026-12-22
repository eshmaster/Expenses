"""Transaction endpoints: list, manual create, correct, delete."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import PARSE_DELETED, SOURCE_MANUAL, EmailMessage, Transaction
from app.schemas import TransactionCreate, TransactionUpdate
from app.services import fx
from app.services.categorize import categorize, is_generic, learn
from app.services.gmail import unlink_and_delete
from app.services.timeutil import as_utc, local_now

router = APIRouter(prefix="/api/transactions", tags=["transactions"])


def _needs_review(t: Transaction) -> bool:
    if t.reviewed:
        return False
    return t.duplicate_of_id is not None or t.confidence < get_settings().llm_review_threshold


def _serialize(t: Transaction) -> dict:
    when = as_utc(t.txn_date)
    return {
        "id": t.id,
        "merchant": t.merchant or t.merchant_raw,
        "merchant_raw": t.merchant_raw,
        "amount": str(t.amount),  # string preserves exact decimal precision
        "amount_base": str(t.amount_base) if t.amount_base is not None else None,
        "currency": t.currency,
        "direction": t.direction,
        # Local wall-clock time, so no offset (see timeutil)
        "date": when.replace(tzinfo=None).isoformat() if when else None,
        "card_last4": t.card_last4,
        "category": t.category or "Other",
        "source": t.source,
        "confidence": t.confidence,
        "from_ai": (t.parser or "").startswith("llm:"),
        "duplicate_of_id": t.duplicate_of_id,
        "needs_review": _needs_review(t),
    }


def _get(db: Session, txn_id: int) -> Transaction:
    txn = db.get(Transaction, txn_id)
    if txn is None:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return txn


@router.get("")
def list_transactions(db: Session = Depends(get_db)):
    rows = db.execute(
        select(Transaction).order_by(Transaction.txn_date.desc().nullslast(), Transaction.id.desc())
    ).scalars()
    return [_serialize(t) for t in rows]


@router.post("", status_code=201)
def create_transaction(payload: TransactionCreate, db: Session = Depends(get_db)):
    merchant = payload.merchant.strip()
    when = as_utc(payload.date) or local_now()
    txn = Transaction(
        merchant_raw=merchant, merchant=merchant, amount=payload.amount,
        currency=payload.currency, direction=payload.direction, txn_date=when,
        source=SOURCE_MANUAL, confidence=1.0, parser="manual", user_edited=True,
        category=payload.category or ("Income" if payload.direction == "credit" else categorize(db, merchant)),
        amount_base=fx.to_base(db, payload.amount, payload.currency, when),
    )
    if payload.category:
        learn(db, merchant, payload.category)
    db.add(txn)
    db.commit()
    return _serialize(txn)


@router.patch("/{txn_id}")
def update_transaction(txn_id: int, payload: TransactionUpdate, db: Session = Depends(get_db)):
    txn = _get(db, txn_id)
    changes = payload.model_dump(exclude_none=True)
    reviewed, is_duplicate = changes.pop("reviewed", None), changes.pop("is_duplicate", None)
    if "date" in changes:
        changes["txn_date"] = as_utc(changes.pop("date"))
    if "merchant" in changes:
        changes["merchant"] = changes["merchant"].strip()
    for key, value in changes.items():
        setattr(txn, key, value)
    if changes:
        txn.user_edited = True
    if changes.keys() & {"amount", "currency", "txn_date"}:
        txn.amount_base = fx.to_base(db, txn.amount, txn.currency, txn.txn_date)
    if "category" in changes and txn.merchant and not is_generic(txn.merchant):
        learn(db, txn.merchant, txn.category)
        # Same merchant, same category - except rows corrected individually.
        db.execute(
            update(Transaction)
            .where(Transaction.merchant == txn.merchant, Transaction.user_edited.is_not(True),
                   Transaction.direction == txn.direction)
            .values(category=txn.category)
        )
    if is_duplicate is False:  # "keep both"
        txn.duplicate_of_id = None
    if reviewed is not None:
        txn.reviewed = reviewed
    db.commit()
    return _serialize(txn)


@router.delete("/{txn_id}", status_code=204)
def delete_transaction(txn_id: int, db: Session = Depends(get_db)):
    txn = _get(db, txn_id)
    # Remember the choice, or the next sync would bring it straight back.
    db.execute(
        update(EmailMessage).where(EmailMessage.gmail_message_id == txn.gmail_message_id)
        .values(parse_status=PARSE_DELETED)
    )
    unlink_and_delete(db, txn)
    db.commit()

"""Duplicate detection / reconciliation.

One purchase can produce both a bank/card alert AND a merchant receipt. We flag
the second one as a suspected duplicate of the first (matching amount + currency,
a close date, and a DIFFERENT source) rather than auto-deleting — the user
confirms or keeps both in the review queue. Flagged duplicates are excluded from
dashboard totals so a single purchase isn't double-counted.

Matching on different source avoids flagging two genuinely separate same-price
charges from the same merchant (e.g. two RM9 Grab rides).
"""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Transaction

_DATE_WINDOW = timedelta(days=3)


def flag_if_duplicate(db: Session, txn: Transaction) -> int | None:
    """If `txn` looks like a duplicate of an existing transaction, set
    txn.duplicate_of_id and return that id. Otherwise return None."""
    if txn.txn_date is None:
        return None

    candidates = (
        db.execute(
            select(Transaction).where(
                Transaction.id != txn.id,
                Transaction.currency == txn.currency,
                Transaction.amount == txn.amount,
                Transaction.source != txn.source,
                Transaction.duplicate_of_id.is_(None),
            )
        )
        .scalars()
        .all()
    )

    for other in candidates:
        if other.txn_date is None:
            continue
        if abs((txn.txn_date - other.txn_date)) <= _DATE_WINDOW:
            txn.duplicate_of_id = other.id
            return other.id
    return None

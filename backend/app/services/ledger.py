"""The one definition of which transactions count towards totals.

Shared by the dashboard, budgets, anomalies and recurring detection so they
can't disagree. Left out: duplicates (the same purchase seen twice), transfers
(your own money moving, e.g. a wallet top-up) and amounts we couldn't convert.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Transaction
from app.services.timeutil import as_utc, month_key

BASE_CURRENCY = "MYR"
TRANSFERS = "Transfers"
INCOME = "Income"


@dataclass
class Entry:
    txn: Transaction
    when: datetime
    amount: Decimal  # base currency

    @property
    def month(self) -> str:
        return month_key(self.when)

    @property
    def merchant(self) -> str:
        return self.txn.merchant or self.txn.merchant_raw or "Unknown merchant"

    @property
    def category(self) -> str:
        return self.txn.category or "Other"


def entries(db: Session, direction: str = "debit") -> list[Entry]:
    """Counted transactions, oldest first."""
    rows = db.execute(
        select(Transaction).where(
            Transaction.direction == direction,
            Transaction.duplicate_of_id.is_(None),
            Transaction.amount_base.is_not(None),
        )
    ).scalars()
    found = [
        Entry(t, as_utc(t.txn_date) or as_utc(t.created_at), Decimal(t.amount_base))
        for t in rows
        if t.category != TRANSFERS
    ]
    return sorted(found, key=lambda e: e.when)


def spending(db: Session) -> list[Entry]:
    """Purchases, plus refunds as negative amounts. A cancelled order gives your
    own money back, so it lowers spending instead of looking like income."""
    refunds = [Entry(e.txn, e.when, -e.amount) for e in entries(db, "credit") if e.category != INCOME]
    return sorted(entries(db) + refunds, key=lambda e: e.when)


def income(db: Session) -> list[Entry]:
    return [e for e in entries(db, "credit") if e.category == INCOME]

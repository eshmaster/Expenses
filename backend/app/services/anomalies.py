""""Does this look right?" - unusual recent spending worth a glance.

Stateless; marking a transaction reviewed dismisses it. Kept deliberately
quiet: a list that flags every new cafe stops being read. Suspected duplicates
are handled by the review queue, not repeated here.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import timedelta
from decimal import Decimal
from statistics import median

from sqlalchemy.orm import Session

from app.services.ledger import BASE_CURRENCY, Entry, entries
from app.services.timeutil import local_now

RECENT = timedelta(days=45)
LARGE_MULTIPLE = 3
LARGE_MIN = Decimal(50)  # base currency
NEW_MERCHANT_MIN = Decimal(150)
REPEAT_MIN = Decimal(20)
MIN_HISTORY = 4
RARE_CURRENCY_SHARE = 0.05


def _finding(e: Entry, kind: str, message: str) -> dict:
    return {
        "transaction_id": e.txn.id, "type": kind, "message": message,
        "merchant": e.merchant, "amount": str(e.txn.amount),
        "currency": e.txn.currency, "date": e.when.replace(tzinfo=None).isoformat(),
    }


def detect_anomalies(db: Session) -> list[dict]:
    rows = entries(db)
    since = local_now() - RECENT
    currencies = Counter(e.txn.currency for e in rows)
    history: dict[str, list[Entry]] = defaultdict(list)
    findings = []

    for e in rows:
        past = history[e.merchant]
        if e.when >= since and not e.txn.reviewed:
            usual = median(p.amount for p in past) if len(past) >= MIN_HISTORY else None
            if any(p.when.date() == e.when.date() and p.txn.amount == e.txn.amount
                   and p.txn.currency == e.txn.currency for p in past) and e.amount >= REPEAT_MIN:
                findings.append(_finding(e, "repeat_charge", "Same amount charged twice that day"))
            elif usual and e.amount >= LARGE_MIN and e.amount > usual * LARGE_MULTIPLE:
                findings.append(_finding(
                    e, "large_amount", f"Usually around {BASE_CURRENCY} {usual:,.2f} here"))
            elif not past and e.amount >= NEW_MERCHANT_MIN:
                findings.append(_finding(e, "new_merchant", "First time paying here, and a larger amount"))
            elif (e.txn.currency != BASE_CURRENCY and len(rows) >= 20
                  and currencies[e.txn.currency] / len(rows) < RARE_CURRENCY_SHARE):
                findings.append(_finding(e, "foreign_currency", f"You rarely pay in {e.txn.currency}"))
        past.append(e)

    return findings[::-1]

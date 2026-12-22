"""Recurring charge detection: a steady amount at a steady interval."""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
from statistics import median

from sqlalchemy.orm import Session

from app.services.ledger import Entry, entries
from app.services.timeutil import local_now

# label, monthly multiplier, min/max days between charges, charges needed
_PERIODS = [
    ("weekly", Decimal(52) / 12, 6, 8, 4),
    ("monthly", Decimal(1), 25, 35, 2),
    ("yearly", Decimal(1) / 12, 355, 375, 2),
]
AMOUNT_TOLERANCE = Decimal("0.15")  # FX moves the converted amount slightly


def _subscription(merchant: str, rows: list[Entry]) -> dict | None:
    latest = rows[-1]
    # Follow the latest price; one-off purchases at the same shop are skipped.
    same = [e for e in rows if abs(e.amount - latest.amount) <= latest.amount * AMOUNT_TOLERANCE]
    gaps = [(b.when.date() - a.when.date()).days for a, b in zip(same, same[1:])]
    if not gaps:
        return None
    gap = median(gaps)
    for label, per_month, low, high, needed in _PERIODS:
        steady = sum(low <= g <= high for g in gaps) >= len(gaps) * 0.75
        if not (low <= gap <= high and steady and len(same) >= needed):
            continue
        due = latest.when + timedelta(days=round(gap))
        if due + timedelta(days=round(gap * 0.5)) < local_now():
            return None  # stopped: probably cancelled
        return {
            "merchant": merchant, "category": latest.category, "currency": latest.txn.currency,
            "amount": str(latest.txn.amount), "period": label, "occurrences": len(same),
            "last_date": latest.when.date().isoformat(), "next_estimated": due.date().isoformat(),
            "monthly_estimate": str((latest.amount * per_month).quantize(Decimal("0.01"))),
        }
    return None


def detect_recurring(db: Session) -> dict:
    by_merchant: dict[str, list[Entry]] = defaultdict(list)
    for e in entries(db):
        by_merchant[e.merchant].append(e)
    found = [s for m, rows in by_merchant.items() if (s := _subscription(m, rows))]
    found.sort(key=lambda s: Decimal(s["monthly_estimate"]), reverse=True)
    total = sum((Decimal(s["monthly_estimate"]) for s in found), Decimal(0))
    return {"subscriptions": found, "monthly_total_base": str(total)}

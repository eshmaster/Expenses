"""Recurring / subscription detection.

Groups debits by merchant and flags those that repeat on a regular cadence with
a stable amount — likely subscriptions (Netflix, Spotify, app stores, etc.) the
user might want to spot. Heuristic and stateless; recomputed on request.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
from statistics import mean, median

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Transaction
from app.services.timeutil import as_utc

MIN_OCCURRENCES = 3
AMOUNT_SPREAD = Decimal("0.35")  # max (hi-lo)/median to count as "same" amount

# (label, monthly multiplier, interval lo, interval hi) in days
_PERIODS = [
    ("weekly", Decimal("4.33"), 6, 8),
    ("biweekly", Decimal("2.17"), 13, 16),
    ("monthly", Decimal("1"), 25, 35),
    ("yearly", Decimal("1") / Decimal("12"), 360, 370),
]


def detect_recurring(db: Session) -> dict:
    txns = db.execute(select(Transaction)).scalars().all()

    by_merchant: dict[str, list[tuple]] = defaultdict(list)
    for t in txns:
        merchant = t.merchant or t.merchant_raw
        dt = as_utc(t.txn_date)
        if t.direction != "debit" or not merchant or dt is None:
            continue
        by_merchant[merchant].append((dt, Decimal(t.amount), t.currency))

    subscriptions: list[dict] = []
    for merchant, items in by_merchant.items():
        if len(items) < MIN_OCCURRENCES:
            continue
        items.sort(key=lambda x: x[0])
        dates = [d for d, _, _ in items]
        amounts = [a for _, a, _ in items]
        currency = items[-1][2]

        intervals = [(dates[i] - dates[i - 1]).days for i in range(1, len(dates))]
        avg_interval = mean(intervals)
        amt_med = median(amounts)

        period = next(
            (
                (label, mult)
                for label, mult, lo, hi in _PERIODS
                if lo <= avg_interval <= hi
            ),
            None,
        )
        if period is None or amt_med <= 0:
            continue
        # Amount must be stable to be a subscription (not just frequent spending).
        if (max(amounts) - min(amounts)) > amt_med * AMOUNT_SPREAD:
            continue

        label, monthly_mult = period
        monthly = (amt_med * monthly_mult).quantize(Decimal("0.01"))
        subscriptions.append(
            {
                "merchant": merchant,
                "currency": currency,
                "amount": str(amt_med),
                "period": label,
                "occurrences": len(items),
                "avg_interval_days": round(avg_interval),
                "last_date": dates[-1].isoformat(),
                "next_estimated": (dates[-1] + timedelta(days=round(avg_interval))).date().isoformat(),
                "monthly_estimate": str(monthly),
            }
        )

    subscriptions.sort(key=lambda s: Decimal(s["monthly_estimate"]), reverse=True)
    monthly_total = sum((Decimal(s["monthly_estimate"]) for s in subscriptions), Decimal("0"))
    return {"subscriptions": subscriptions, "monthly_total_base": str(monthly_total)}

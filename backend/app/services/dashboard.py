"""Dashboard aggregations for one month, in the base currency."""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Transaction
from app.services.ledger import BASE_CURRENCY, Entry, entries
from app.services.timeutil import as_utc, local_now, month_key, recent_months


def _ranked(rows: list[Entry], key: str) -> list[dict]:
    totals: dict[str, Decimal] = defaultdict(Decimal)
    counts: dict[str, int] = defaultdict(int)
    for e in rows:
        totals[getattr(e, key)] += e.amount
        counts[getattr(e, key)] += 1
    ordered = sorted(totals.items(), key=lambda kv: kv[1], reverse=True)
    return [{key: k, "total": str(v), "count": counts[k]} for k, v in ordered]


def build_summary(db: Session, month: str | None = None) -> dict:
    now = local_now()
    month = month or month_key(now)
    debits, credits = entries(db, "debit"), entries(db, "credit")

    by_month: dict[str, Decimal] = defaultdict(Decimal)
    for e in debits:
        by_month[e.month] += e.amount

    # Compare like with like: for the current month, only the same days so far.
    prev = recent_months(month, 2)[0]
    partial = month == month_key(now)
    prev_spend = sum(
        (e.amount for e in debits if e.month == prev and (not partial or e.when.day <= now.day)),
        Decimal(0),
    )
    # Keep the chart still while browsing recent months; only slide it for older ones.
    window = recent_months(month_key(now), 6)
    if month not in window:
        window = recent_months(month, 6)
    spent = [e for e in debits if e.month == month]
    unconverted = [
        t for t in db.execute(select(Transaction).where(Transaction.amount_base.is_(None))).scalars()
        if month_key(as_utc(t.txn_date) or as_utc(t.created_at)) == month
    ]
    first = db.scalar(select(func.min(Transaction.txn_date)))
    return {
        "month": month,
        "current_month": month_key(now),
        "first_month": month_key(first) if first else month_key(now),
        "base_currency": BASE_CURRENCY,
        "spend_base": str(by_month[month]),
        "income_base": str(sum((e.amount for e in credits if e.month == month), Decimal(0))),
        "prev_spend_base": str(prev_spend),
        "prev_is_partial": partial,
        "by_category": _ranked(spent, "category"),
        "top_merchants": _ranked(spent, "merchant")[:6],
        "monthly_trend": [{"month": k, "total": str(by_month[k])} for k in window],
        "unconverted_count": len(unconverted),
    }

"""Dashboard aggregations.

Computed in Python (single-user, modest data volume) to stay portable and avoid
SQLite/SQLCipher date-function quirks. Money math uses Decimal.

Multi-currency: all amounts are reported in the BASE currency (MYR) using each
transaction's `amount_base` (converted at its transaction-date FX rate). A
transaction with no conversion (amount_base is NULL) is excluded and counted in
`unconverted_count`.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Transaction

BASE_CURRENCY = "MYR"


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _month_key(dt: datetime) -> str:
    return f"{dt.year:04d}-{dt.month:02d}"


def _recent_month_keys(now: datetime, count: int) -> list[str]:
    keys: list[str] = []
    y, m = now.year, now.month
    for _ in range(count):
        keys.append(f"{y:04d}-{m:02d}")
        m -= 1
        if m == 0:
            m = 12
            y -= 1
    return list(reversed(keys))


def build_summary(db: Session) -> dict:
    now = datetime.now(timezone.utc)
    this_month = _month_key(now)
    trend_keys = _recent_month_keys(now, 6)

    txns = db.execute(select(Transaction)).scalars().all()

    spend_base = Decimal("0")
    income_base = Decimal("0")
    by_category: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    by_merchant: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    trend: dict[str, Decimal] = {k: Decimal("0") for k in trend_keys}
    unconverted_count = 0

    for t in txns:
        # Skip suspected duplicates so one purchase isn't counted twice.
        if t.duplicate_of_id is not None:
            continue
        dt = _as_utc(t.txn_date) or _as_utc(t.created_at) or now
        mkey = _month_key(dt)

        # Everything is reported in MYR via amount_base; skip if not converted.
        if t.amount_base is None:
            if mkey == this_month and t.direction == "debit":
                unconverted_count += 1
            continue
        amount = Decimal(t.amount_base)

        if t.direction == "credit":
            if mkey == this_month:
                income_base += amount
            continue

        # debit
        if mkey == this_month:
            spend_base += amount
            by_category[t.category or "Other"] += amount
            by_merchant[t.merchant or t.merchant_raw or "(unknown)"] += amount
        if mkey in trend:
            trend[mkey] += amount

    by_category_list = sorted(
        ({"category": k, "total": str(v)} for k, v in by_category.items()),
        key=lambda x: Decimal(x["total"]),
        reverse=True,
    )
    top_merchants = sorted(
        ({"merchant": k, "total": str(v)} for k, v in by_merchant.items()),
        key=lambda x: Decimal(x["total"]),
        reverse=True,
    )[:5]

    return {
        "month": this_month,
        "base_currency": BASE_CURRENCY,
        "spend_base": str(spend_base),
        "income_base": str(income_base),
        "by_category": by_category_list,
        "top_merchants": top_merchants,
        "monthly_trend": [{"month": k, "total": str(trend[k])} for k in trend_keys],
        "unconverted_count": unconverted_count,
    }

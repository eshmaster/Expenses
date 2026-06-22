"""Dashboard aggregations.

Computed in Python (single-user, modest data volume) to stay portable and avoid
SQLite/SQLCipher date-function quirks. Money math uses Decimal.

Multi-currency note: category/merchant/trend breakdowns are reported in the BASE
currency only (MYR). Other currencies are summed separately for the headline and
counted, with full conversion deferred to Phase 6. Mixing currencies in one sum
would be wrong, so we don't.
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

    spend_by_ccy: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    income_by_ccy: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    by_category: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    by_merchant: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    trend: dict[str, Decimal] = {k: Decimal("0") for k in trend_keys}
    other_ccy_count = 0

    for t in txns:
        # Skip suspected duplicates so one purchase isn't counted twice.
        if t.duplicate_of_id is not None:
            continue
        dt = _as_utc(t.txn_date) or _as_utc(t.created_at) or now
        mkey = _month_key(dt)
        amount = Decimal(t.amount)

        if mkey == this_month:
            if t.direction == "credit":
                income_by_ccy[t.currency] += amount
            else:
                spend_by_ccy[t.currency] += amount
                if t.currency != BASE_CURRENCY:
                    other_ccy_count += 1

        # Base-currency-only breakdowns.
        if t.currency != BASE_CURRENCY:
            continue
        if t.direction == "debit":
            if mkey == this_month:
                by_category[t.category or "Other"] += amount
                by_merchant[t.merchant or t.merchant_raw or "(unknown)"] += amount
            if mkey in trend:
                trend[mkey] += amount

    def _ccy_list(d: dict[str, Decimal]) -> list[dict]:
        return [{"currency": c, "total": str(v)} for c, v in sorted(d.items())]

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
        "spend_by_currency": _ccy_list(spend_by_ccy),
        "income_by_currency": _ccy_list(income_by_ccy),
        "by_category": by_category_list,
        "top_merchants": top_merchants,
        "monthly_trend": [{"month": k, "total": str(trend[k])} for k in trend_keys],
        "other_currency_count": other_ccy_count,
    }

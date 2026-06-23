"""Per-category budget tracking (base currency, current month)."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Budget, Transaction
from app.services.categorize import DEFAULT_CATEGORIES
from app.services.timeutil import as_utc

BASE_CURRENCY = "MYR"
NEAR_RATIO = Decimal("0.8")


def category_spend_this_month(db: Session) -> dict[str, Decimal]:
    now = datetime.now(timezone.utc)
    ym = (now.year, now.month)
    out: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    for t in db.execute(select(Transaction)).scalars():
        # MYR-equivalent (amount_base); skip credits, duplicates, unconverted.
        if t.direction != "debit" or t.duplicate_of_id is not None or t.amount_base is None:
            continue
        dt = as_utc(t.txn_date) or as_utc(t.created_at) or now
        if (dt.year, dt.month) == ym:
            out[t.category or "Other"] += Decimal(t.amount_base)
    return out


def list_budgets(db: Session) -> list[dict]:
    spend = category_spend_this_month(db)
    budgets = {b.category: b for b in db.execute(select(Budget)).scalars()}

    rows: list[dict] = []
    # Include every category that has a budget or any spend this month.
    categories = [c for c in DEFAULT_CATEGORIES if c in budgets or c in spend]
    for cat in categories:
        spent = spend.get(cat, Decimal("0"))
        budget = budgets.get(cat)
        limit = budget.monthly_limit if budget else None
        if limit and limit > 0:
            pct = float(spent / limit)
            status = "over" if spent >= limit else ("near" if spent >= limit * NEAR_RATIO else "ok")
        else:
            pct = None
            status = "none"
        rows.append(
            {
                "category": cat,
                "limit": str(limit) if limit is not None else None,
                "spent": str(spent),
                "currency": BASE_CURRENCY,
                "pct": pct,
                "status": status,
            }
        )
    rows.sort(key=lambda r: Decimal(r["spent"]), reverse=True)
    return rows


def set_budget(db: Session, category: str, limit: Decimal | None) -> None:
    existing = db.get(Budget, category)
    if not limit or limit <= 0:
        if existing:
            db.delete(existing)
        db.commit()
        return
    if existing:
        existing.monthly_limit = limit
    else:
        db.add(Budget(category=category, monthly_limit=limit, currency=BASE_CURRENCY))
    db.commit()

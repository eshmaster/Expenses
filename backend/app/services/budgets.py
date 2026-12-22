"""Per-category monthly budgets (base currency)."""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Budget
from app.services.ledger import BASE_CURRENCY, spending
from app.services.timeutil import local_now, month_key

NEAR_RATIO = Decimal("0.8")


def list_budgets(db: Session, month: str | None = None) -> list[dict]:
    """Every budget with its spend, most used first."""
    month = month or month_key(local_now())
    spend: dict[str, Decimal] = defaultdict(Decimal)
    for e in spending(db):
        if e.month == month:
            spend[e.category] += e.amount

    rows = []
    for b in db.execute(select(Budget)).scalars():
        spent, limit = spend[b.category], Decimal(b.monthly_limit)
        ratio = spent / limit
        rows.append({
            "category": b.category, "limit": str(limit), "spent": str(spent),
            "currency": BASE_CURRENCY, "pct": float(ratio),
            "status": "over" if ratio > 1 else "near" if ratio >= NEAR_RATIO else "ok",
        })
    return sorted(rows, key=lambda r: r["pct"], reverse=True)


def set_budget(db: Session, category: str, limit: Decimal | None) -> None:
    existing = db.get(Budget, category)
    if not limit:
        if existing:
            db.delete(existing)
    elif existing:
        existing.monthly_limit = limit
    else:
        db.add(Budget(category=category, monthly_limit=limit, currency=BASE_CURRENCY))
    db.commit()

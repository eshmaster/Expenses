"""Anomaly detection — "Does this look right?" findings.

Stateless: recomputed from the transaction history on each request. We surface
four kinds of unusual spending for RECENT transactions (so the card stays
current), skipping ones the user has already reviewed (that's the dismiss):

  - large_amount   : much larger than usual for that merchant
  - new_merchant   : first ever charge from a merchant
  - foreign_currency: a currency the user rarely transacts in
  - duplicate      : reconciliation flagged it as a possible double charge
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from statistics import median

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Transaction
from app.services.timeutil import as_utc

BASE_CURRENCY = "MYR"
RECENT_DAYS = 60
LARGE_MULTIPLE = Decimal("2.5")  # vs merchant median
LARGE_MIN_AMOUNT = Decimal("30")  # ignore trivial absolute amounts
MIN_HISTORY = 3  # need this many prior charges to judge "usual"
RARE_CURRENCY_SHARE = 0.15


def _finding(t: Transaction, kind: str, message: str) -> dict:
    return {
        "transaction_id": t.id,
        "type": kind,
        "message": message,
        "merchant": t.merchant or t.merchant_raw or "(unknown)",
        "amount": str(t.amount),
        "currency": t.currency,
        "date": t.txn_date.isoformat() if t.txn_date else None,
    }


def detect_anomalies(db: Session) -> list[dict]:
    txns = (
        db.execute(select(Transaction).order_by(Transaction.txn_date.asc().nullslast()))
        .scalars()
        .all()
    )
    now = datetime.now(timezone.utc)

    # Currency frequency across all debits (to judge "rare currency").
    ccy_counts = Counter(t.currency for t in txns if t.direction == "debit")
    total_debits = sum(ccy_counts.values()) or 1

    # How many times each merchant appears — a "new merchant" is only interesting
    # if it stays rare (a bulk import makes every merchant's first charge look
    # new, including ones you use constantly like Grab).
    merchant_counts = Counter(
        (t.merchant or t.merchant_raw)
        for t in txns
        if t.direction == "debit" and (t.merchant or t.merchant_raw)
    )

    history: dict[str, list[Decimal]] = defaultdict(list)  # merchant -> base amounts
    seen_merchant: set[str] = set()
    findings: list[dict] = []

    for t in txns:
        dt = as_utc(t.txn_date) or as_utc(t.created_at)
        recent = dt is not None and (now - dt) <= timedelta(days=RECENT_DAYS)
        merchant = t.merchant or t.merchant_raw

        if t.direction != "debit":
            if merchant:
                seen_merchant.add(merchant)
            continue

        amount = Decimal(t.amount)
        # New AND rare (<=2 lifetime charges) — not a merchant you use regularly.
        is_new = (
            bool(merchant)
            and merchant not in seen_merchant
            and merchant_counts[merchant] <= 2
        )

        # Only flag recent, not-yet-reviewed transactions.
        if recent and not t.reviewed:
            if t.duplicate_of_id is not None:
                findings.append(
                    _finding(t, "duplicate", f"Possible duplicate of #{t.duplicate_of_id}")
                )
            elif is_new:
                findings.append(_finding(t, "new_merchant", f"First charge from {merchant}"))
            elif (
                t.currency == BASE_CURRENCY
                and merchant
                and len(history[merchant]) >= MIN_HISTORY
            ):
                med = median(history[merchant])
                if med > 0 and amount >= LARGE_MIN_AMOUNT and amount > med * LARGE_MULTIPLE:
                    findings.append(
                        _finding(
                            t,
                            "large_amount",
                            f"{t.currency} {amount} is unusually high for {merchant} "
                            f"(usually around {t.currency} {med}).",
                        )
                    )

            if (
                t.currency != BASE_CURRENCY
                and ccy_counts[t.currency] / total_debits < RARE_CURRENCY_SHARE
            ):
                findings.append(
                    _finding(t, "foreign_currency", f"Unusual currency: {t.currency}")
                )

        # Update history AFTER judging, so "large" compares to prior charges only.
        if t.currency == BASE_CURRENCY and merchant:
            history[merchant].append(amount)
        if merchant:
            seen_merchant.add(merchant)

    findings.sort(key=lambda f: f["date"] or "", reverse=True)
    return findings

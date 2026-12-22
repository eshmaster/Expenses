"""Match card/bank alerts to the merchant receipt for the same purchase.

Paying by card produces two emails. The receipt is kept (it names the shop and
what you bought) and the alert is linked to it as a duplicate, which removes it
from totals. Obvious pairs are settled silently; plausible ones go to review.
"""

from __future__ import annotations

import re
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import SOURCE_BANK_ALERT, SOURCE_RECEIPT, Transaction
from app.services.ledger import INCOME, TRANSFERS
from app.services.timeutil import as_utc

_WINDOW = timedelta(days=2)
_STRONG, _WEAK = 2, 1


def _words(name: str | None) -> set[str]:
    return {w for w in re.split(r"\W+", (name or "").lower()) if len(w) > 2}


def _match(alert: Transaction, receipt: Transaction) -> int:
    if alert.merchant and alert.merchant == receipt.merchant:
        return _STRONG
    # Alerts name the platform ("Grab* A-123", "GOOGLE*INSTAGRAM"), receipts
    # name the shop; the receipt's parser says which platform sent it.
    platform = (receipt.parser or "").split(":")[0]
    if platform in ("grab", "google") and (alert.merchant_raw or "").lower().startswith(platform):
        return _STRONG
    if not alert.merchant or _words(alert.merchant) & _words(receipt.merchant):
        return _WEAK
    return 0


def _mark_own_transfers(rows: list[Transaction]) -> None:
    """Money sent from the user's BCA through Wise lands in Maybank within
    minutes, looking like income. The bank doesn't name the sender, so go by
    timing and value. BCA reports Jakarta time, an hour behind Kuala Lumpur."""
    sent = [t for t in rows if t.parser == "bca:own" and t.txn_date and t.amount_base]
    for t in rows:
        if t.parser != "maybank:received" or t.user_edited or t.category != INCOME or not (t.txn_date and t.amount_base):
            continue
        for s in sent:
            gap = as_utc(t.txn_date) - as_utc(s.txn_date)
            left = Decimal(t.amount_base) / Decimal(s.amount_base)  # Wise keeps a few percent
            if timedelta(minutes=-5) <= gap <= timedelta(hours=2) and Decimal("0.9") <= left <= Decimal("1.02"):
                t.category = TRANSFERS
                sent.remove(s)
                break


def reconcile(db: Session) -> int:
    """Link every unmatched alert to its receipt. Returns how many were linked."""
    rows = db.execute(select(Transaction)).scalars().all()
    _mark_own_transfers(rows)
    receipts = [t for t in rows if t.source == SOURCE_RECEIPT and t.txn_date and not t.duplicate_of_id]
    alerts = [t for t in rows if t.source == SOURCE_BANK_ALERT and t.txn_date]
    # A receipt pairs with one alert per sender (a bank and a card processor
    # may both report it), so two identical rides need two alerts.
    taken = {(a.duplicate_of_id, a.parser) for a in alerts if a.duplicate_of_id}

    pairs = []
    for a in alerts:
        # reviewed + unlinked means the user chose to keep it separate
        if a.duplicate_of_id or a.reviewed or a.category == TRANSFERS:
            continue
        for r in receipts:
            gap = abs(as_utc(a.txn_date) - as_utc(r.txn_date))
            if (a.amount, a.currency, a.direction) == (r.amount, r.currency, r.direction) and gap <= _WINDOW:
                if score := _match(a, r):
                    pairs.append((-score, gap, a.id, r.id, a, r))

    linked = 0
    for neg_score, _, _, _, a, r in sorted(pairs, key=lambda p: p[:4]):
        if a.duplicate_of_id or (r.id, a.parser) in taken:
            continue
        a.duplicate_of_id = r.id
        a.reviewed = -neg_score == _STRONG
        taken.add((r.id, a.parser))
        linked += 1
    db.commit()
    return linked

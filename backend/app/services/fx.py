"""Currency conversion to the base currency (MYR).

Uses frankfurter.app (free, no API key, ECB reference rates including MYR/IDR).
Each charge is converted at its OWN transaction-date rate, not today's. Rates are
cached per (date, currency) in the DB so we don't re-hit the API. Conversion is
best-effort: if the rate can't be fetched, we return None and the transaction is
simply excluded from base-currency totals (never guessed).
"""

from __future__ import annotations

import json
import logging
import time
import urllib.request
from datetime import date as date_type
from datetime import datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import FxRate, Transaction

logger = logging.getLogger("expenses.fx")

BASE_CURRENCY = "MYR"
_API = "https://api.frankfurter.app"
_TIMEOUT = 5
_retry_after = 0.0


def _fetch(endpoint: str, src: str) -> Decimal | None:
    # Ask for MYR -> src and invert: small currencies are rounded to a couple of
    # significant digits the other way round (IDR -> MYR is ~0.0002).
    url = f"{_API}/{endpoint}?from={BASE_CURRENCY}&to={src}"
    # A User-Agent is required — the provider (behind Cloudflare) 403s the
    # default urllib agent.
    req = urllib.request.Request(url, headers={"User-Agent": "Expenses/1.0"})
    with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:  # noqa: S310 (fixed host)
        data = json.loads(resp.read().decode("utf-8"))
    rate = data.get("rates", {}).get(src)
    return (1 / Decimal(str(rate))).quantize(Decimal("1e-8")) if rate else None


def _fetch_rate(as_of: str, src: str) -> Decimal | None:
    """Rate on the given date, falling back to the latest available rate (the
    requested date may be a weekend/holiday or beyond the provider's data)."""
    try:
        rate = _fetch(as_of, src)
        if rate is not None:
            return rate
    except Exception:
        logger.info("FX dated fetch failed for %s on %s; trying latest", src, as_of)
    try:
        return _fetch("latest", src)
    except Exception:
        logger.warning("FX latest fetch failed for %s", src)
        return None


def get_rate(db: Session, as_of: str, src: str) -> Decimal | None:
    src = src.upper()
    if src == BASE_CURRENCY:
        return Decimal("1")
    cached = db.get(FxRate, (as_of, src))
    if cached:
        return cached.rate_to_base
    # After a failure, stop trying for a minute: a sync converting hundreds of
    # rows while offline would otherwise wait for a timeout on each one.
    global _retry_after
    if time.monotonic() < _retry_after:
        return None
    rate = _fetch_rate(as_of, src)
    if rate is None:
        _retry_after = time.monotonic() + 60
        return None
    db.add(FxRate(as_of=as_of, src_currency=src, rate_to_base=rate))
    db.flush()  # the caller owns the transaction
    return rate


def to_base(db: Session, amount: Decimal, currency: str, when: datetime | None) -> Decimal | None:
    """Convert `amount` of `currency` to MYR using the rate on `when`'s date."""
    as_of = (when.date() if when else date_type.today()).isoformat()
    rate = get_rate(db, as_of, currency)
    if rate is None:
        return None
    return (Decimal(amount) * rate).quantize(Decimal("0.01"))


def backfill_missing(db: Session) -> dict:
    """Compute amount_base for any transaction that doesn't have one yet."""
    rows = (
        db.execute(select(Transaction).where(Transaction.amount_base.is_(None)))
        .scalars()
        .all()
    )
    converted = failed = 0
    for t in rows:
        base = to_base(db, Decimal(t.amount), t.currency, t.txn_date)
        if base is None:
            failed += 1
            continue
        t.amount_base = base
        converted += 1
    db.commit()
    return {"converted": converted, "failed": failed}

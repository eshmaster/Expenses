"""Reset the isolated DB to fake data that lights up every dashboard card.

Piped into the drive backend by `driver.mjs seed`; dates are relative to now.
"""
import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal

# Refuse to run against anything but the throwaway database: this deletes rows.
assert os.environ.get("DATABASE_PATH", "").endswith("drive.db"), "not the drive stack"

from sqlalchemy import delete

from app.db import SessionLocal
from app.models import Budget, MerchantCategory, Transaction
from app.services import fx

now = datetime.now(timezone.utc)
db = SessionLocal()
for model in (Transaction, Budget, MerchantCategory):
    db.execute(delete(model))


def add(merchant, amount, days, category, currency="MYR", **kw):
    when = now - timedelta(days=days)
    row = Transaction(
        merchant=merchant, merchant_raw=merchant, amount=Decimal(amount),
        currency=currency, txn_date=when, category=category,
        amount_base=fx.to_base(db, Decimal(amount), currency, when),
        **{"source": "receipt", "parser": "seed", "confidence": 0.95,
           "direction": "debit", **kw},
    )
    db.add(row)
    db.flush()
    return row


add("Fake Employer", "3000.00", 0, "Income", direction="credit", source="bank_alert")
for d in (90, 60, 30, 0):
    add("Netflix", "55.00", d, "Entertainment")  # -> recurring card
for d, amt in ((40, "12.00"), (35, "15.00"), (20, "11.00"), (0, "95.00")):
    add("Grab", amt, d, "Transport")  # last one -> large_amount anomaly
add("Overseas Shop", "10.00", 0, "Shopping", currency="USD")  # live FX lookup
alert = add("Nando's", "54.30", 0, "Food & Dining", source="bank_alert")
add("Nando's", "54.30", 0, "Food & Dining", duplicate_of_id=alert.id)
add("Mystery Kiosk", "7.50", 0, "Other", confidence=0.4)  # -> review queue
db.add(Budget(category="Transport", monthly_limit=Decimal("50")))
db.commit()
print("seeded", db.query(Transaction).count(), "transactions")

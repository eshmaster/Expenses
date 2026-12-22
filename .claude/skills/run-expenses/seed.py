"""Reset the isolated DB to fake data that lights up every dashboard card.

Piped into the drive backend by `driver.mjs seed`; dates are relative to now.
"""
import os
from datetime import timedelta
from decimal import Decimal

# Refuse to run against anything but the throwaway database: this deletes rows.
assert os.environ.get("DATABASE_PATH", "").endswith("drive.db"), "not the drive stack"

from sqlalchemy import delete

from app.db import SessionLocal
from app.main import app  # noqa: F401  (registers every model)
from app.models import Budget, EmailMessage, MerchantCategory, OAuthCredential, Transaction
from app.services import fx
from app.services.categorize import categorize
from app.services.timeutil import local_now

now = local_now()
db = SessionLocal()
for model in (Transaction, Budget, MerchantCategory, EmailMessage, OAuthCredential):
    db.execute(delete(model))


def add(merchant, amount, days, currency="MYR", **kw):
    when = now - timedelta(days=days)
    direction = kw.get("direction", "debit")
    category = kw.pop("category", None) or categorize(db, merchant, direction)
    row = Transaction(
        merchant=merchant, merchant_raw=merchant, amount=Decimal(amount),
        currency=currency, txn_date=when, category=category,
        amount_base=fx.to_base(db, Decimal(amount), currency, when),
        **{"source": "receipt", "parser": "seed", "confidence": 0.95, "direction": "debit", **kw},
    )
    db.add(row)
    db.flush()
    return row


for d in (0, 31, 61, 92, 122):
    add("Incoming transfer", "3000.00", d, direction="credit", source="bank_alert", card_last4="1234")
    add("TIME Internet", "139.00", d + 2, source="bank_alert")
    add("YouTube", "17.90", d + 1)
    add("ChatGPT", "99.90", d + 4)
for i in range(60):
    add("Grab", ["9.00", "12.00", "15.50", "11.00"][i % 4], i * 2.3)
    add(["Warung Contoh", "Burger Test", "Kopi Contoh", "Nando's"][i % 4], ["18.50", "38.80", "12.90", "54.30"][i % 4],
        i * 2.1 + 0.2, category="Food & Dining")
for i in range(12):
    add("Jaya Grocer", str(60 + i * 7), i * 11 + 3)
add("Bakmi Contoh", "83717", 1, currency="IDR", category="Food & Dining")  # live FX lookup
add("GrabPay top-up", "50.00", 2, source="bank_alert")  # a transfer: not spending
receipt = add("Mobile Legends: Bang Bang", "24.61", 1)
add("Google Play", "24.61", 1, source="bank_alert", duplicate_of_id=receipt.id, card_last4="1234")
add("Mystery Kiosk", "7.50", 0, confidence=0.4, parser="llm:seed")  # unsure
add("Grab", "95.00", 0)  # far above usual
db.add(Budget(category="Food & Dining", monthly_limit=Decimal("450")))
db.add(Budget(category="Transport", monthly_limit=Decimal("150")))
db.add(Budget(category="Groceries", monthly_limit=Decimal("400")))
db.commit()
print("seeded", db.query(Transaction).count(), "transactions")

"""Auto-categorization that learns from corrections.

Order of precedence when assigning a category to a transaction:
  1. Learned rule  — a merchant the user has previously categorized by hand.
  2. Seed keyword  — built-in defaults (Grab -> Transport, Netflix -> ...).
  3. Fallback      — "Income" for credits, otherwise "Other".

When the user corrects a category we persist merchant -> category (learn), so the
next transaction for that merchant is categorized the user's way automatically.
"""

from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import MerchantCategory

# The fixed category vocabulary the UI offers. "Other" is the catch-all.
DEFAULT_CATEGORIES = [
    "Food & Dining",
    "Groceries",
    "Transport",
    "Shopping",
    "Entertainment",
    "Bills & Utilities",
    "Health",
    "Travel",
    "Transfers",
    "Income",
    "Other",
]

# (pattern matched against the merchant name, category). First match wins.
_SEED_RULES: list[tuple[re.Pattern, str]] = [
    (re.compile(r"grabfood|foodpanda|nando|mcdonald|kfc|starbucks|restoran|"
                r"restaurant|cafe|coffee|pizza|burger|makan|kopitiam", re.I), "Food & Dining"),
    (re.compile(r"grab|gojek|uber|taxi|\bmrt\b|\blrt\b|touch.?n.?go|\btng\b|"
                r"petrol|shell|petronas|petron|parking", re.I), "Transport"),
    (re.compile(r"tesco|aeon|lotus|giant|speedmart|cold storage|village grocer|"
                r"jaya grocer|grocer|supermarket|mydin", re.I), "Groceries"),
    (re.compile(r"shopee|lazada|tokopedia|zalora|uniqlo|ikea|amazon|shein", re.I), "Shopping"),
    (re.compile(r"netflix|spotify|disney|youtube|steam|playstation|google play|"
                r"apple|hbo|viu|iflix", re.I), "Entertainment"),
    (re.compile(r"\btnb\b|unifi|maxis|celcom|digi|astro|electric|water|insurance|"
                r"takaful|\bbill\b|prepaid|postpaid", re.I), "Bills & Utilities"),
    (re.compile(r"pharmacy|guardian|watson|clinic|hospital|health|caring", re.I), "Health"),
    (re.compile(r"airbnb|booking\.com|agoda|klook|airasia|flight|hotel|expedia|"
                r"trip\.com", re.I), "Travel"),
]


def lookup_learned(db: Session, merchant: str | None) -> str | None:
    if not merchant:
        return None
    row = db.get(MerchantCategory, merchant)
    return row.category if row else None


def categorize(db: Session, merchant: str | None, direction: str) -> str:
    learned = lookup_learned(db, merchant)
    if learned:
        return learned
    if merchant:
        for pattern, category in _SEED_RULES:
            if pattern.search(merchant):
                return category
    if direction == "credit":
        return "Income"
    return "Other"


def learn(db: Session, merchant: str | None, category: str) -> None:
    """Remember merchant -> category from a user correction (upsert)."""
    if not merchant:
        return
    row = db.get(MerchantCategory, merchant)
    if row is None:
        db.add(MerchantCategory(merchant=merchant, category=category))
    else:
        row.category = category

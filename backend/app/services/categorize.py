"""Auto-categorization that learns from corrections.

Order of precedence when assigning a category to a transaction:
  1. Learned rule  — a merchant the user has previously categorized by hand.
  2. Parser hint   — the email itself says what it was (a GrabFood order).
  3. Seed keyword  — built-in defaults (Grab -> Transport, Netflix -> ...).
  4. Fallback      — "Other". Only real income gets "Income" (from the parser or
                     the user); any other money in is a refund.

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
    "Software",
    "Bills & Utilities",
    "Health",
    "Education",
    "Travel",
    "Transfers",
    "Income",
    "Other",
]


def _rule(words: str, category: str) -> tuple[re.Pattern, str]:
    # Whole words only: "digi" must not match "Digital", nor "apple" "Applebee".
    return re.compile(rf"\b(?:{words})\b", re.I), category


# Matched against the merchant name; first match wins.
_SEED_RULES = [
    _rule("top-up", "Transfers"),
    _rule("grab ?mart|tesco|lotus'?s?|aeon|giant|(?:99 )?speedmart|cold storage|jaya grocer|village grocer|"
          "grocer(?:y|ies)?|supermarket|mydin|indomaret|alfamart|superindo|hypermart|family ?mart|7-eleven", "Groceries"),
    _rule("grab ?food|foodpanda|nando'?s|mcdonald'?s|kfc|starbucks|zus|kopi|tealive|domino'?s|subway|pizza|"
          "burger|bakmi|mie|noodles?|nasi|ayam|chicken|sushi|ramen|steak|bakery|bistro|kitchen|dapur|warung|"
          "resto(?:ran|rant)?|restaurants?|cafe|caf\u00e9|coffee|makan|kopitiam|mamak|eatery|grill|matcha|tea", "Food & Dining"),
    _rule("grab|gojek|uber|bolt|taxi|mrt|lrt|ktm|rapidkl|touch 'n go|petrol|shell|petronas|petron|pertamina|"
          "parking|parkir|toll|tol", "Transport"),
    _rule("chatgpt|openai|claude|anthropic|github|opencode|cursor|google one|google play|icloud|microsoft|adobe|"
          "notion|figma|proton|brave|vpn|domain|namecheap|hosting|cloud|canva|linkedin|truecaller|getcontact", "Software"),
    _rule("shopee|lazada|tokopedia|zalora|uniqlo|ikea|amazon|shein|temu|blibli|etsy", "Shopping"),
    _rule("netflix|spotify|disney\\+?|youtube|steam|playstation|nintendo|xbox|hbo|viu|discord|mobile legends|"
          "riot|hoyoverse|genshin|wuthering waves|pixiv|itemku|cinema|gsc|tgv|games?|bandcamp", "Entertainment"),
    _rule("time internet|tnb|tenaga|unifi|maxis|celcom|digi|celcomdigi|u ?mobile|telkomsel|indosat|smartfren|xl|indihome|pln|pdam|"
          "astro|electric(?:ity)?|insurance|takaful|prepaid|postpaid|utilities|internet|broadband", "Bills & Utilities"),
    _rule("pharmacy|apotek|guardian|watsons?|clinic|klinik|dental|hospital|caring|gym|fitness", "Health"),
    _rule("coursera|udemy|datacamp|preply|italki|duolingo|nihongo|university|tuition|books?", "Education"),
    _rule("airbnb|booking\\.com|agoda|klook|traveloka|tiket|airasia|airlines?|hotels?|expedia|trip\\.com", "Travel"),
]


def is_generic(merchant: str) -> bool:
    """Names shared by unrelated transfers: correcting one says nothing about the rest."""
    return merchant == "Incoming transfer" or merchant.startswith("Transfer to ")


def lookup_learned(db: Session, merchant: str | None) -> str | None:
    if not merchant:
        return None
    row = db.get(MerchantCategory, merchant)
    return row.category if row else None


def categorize(
    db: Session, merchant: str | None, hint: str | None = None
) -> str:
    """`hint` is a category the parser is sure of (a GrabFood order) or the LLM
    suggested; the user's own correction still beats it."""
    if learned := lookup_learned(db, merchant):
        return learned
    if hint in DEFAULT_CATEGORIES and hint != "Other":
        return hint
    for pattern, category in _SEED_RULES:
        if merchant and pattern.search(merchant):
            return category
    return "Other"


def learn(db: Session, merchant: str | None, category: str) -> None:
    """Remember merchant -> category from a user correction (upsert)."""
    if not merchant or is_generic(merchant):
        return
    row = db.get(MerchantCategory, merchant)
    if row is None:
        db.add(MerchantCategory(merchant=merchant, category=category))
    else:
        row.category = category

"""Find and parse money amounts in email text.

Handles both separator conventions, and whole amounts: real alerts say
"MYR 20", "Rp 83717", "RM 3,500.00" and "Rp1.234.567,89".
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

_CURRENCY = {
    "rm": "MYR", "myr": "MYR", "rp": "IDR", "idr": "IDR",
    "usd": "USD", "us$": "USD", "$": "USD",
    "sgd": "SGD", "s$": "SGD", "eur": "EUR", "€": "EUR", "gbp": "GBP", "£": "GBP",
}
# A bare $ is USD, but never the tail of HK$/A$/NT$: better unread than wrong.
_SYMBOL = r"(?:US\$|(?<![A-Za-z])S\$|(?<![A-Za-z])\$|€|£|\b(?:RM|MYR|Rp|IDR|USD|SGD|EUR|GBP)\b\.?|\b(?:RM|MYR|Rp|IDR|USD)(?=\d))"
_NUMBER = r"\d(?:[\d.,]*\d)?"
# Either order: "RM 9.00" or "29.48 MYR".
MONEY = rf"(?:(?P<sym>{_SYMBOL})\s*(?P<num>{_NUMBER})|(?P<num2>{_NUMBER})\s*(?P<sym2>MYR|IDR|USD|SGD|EUR|GBP)\b)"
MONEY_RE = re.compile(MONEY, re.IGNORECASE)


def parse_number(raw: str) -> Decimal | None:
    s = raw.strip().rstrip(".,")
    seps = [c for c in s if c in ".,"]
    if seps:
        last = max(s.rfind("."), s.rfind(","))
        decimals = len(s) - last - 1
        # The right-most separator is a decimal point only when it is followed by
        # 1-2 digits and isn't a repeated grouping mark ("1.234.567").
        if decimals in (1, 2) and s.count(s[last]) == 1:
            s = re.sub(r"[.,]", "", s[:last]) + "." + s[last + 1 :]
        else:
            s = re.sub(r"[.,]", "", s)
    try:
        return Decimal(s)
    except InvalidOperation:
        return None


def from_match(m: re.Match) -> tuple[Decimal, str] | None:
    symbol = (m.group("sym") or m.group("sym2") or "").lower().rstrip(".")
    value = parse_number(m.group("num") or m.group("num2") or "")
    currency = _CURRENCY.get(symbol)
    return (value, currency) if value is not None and currency else None


def after(label: str, text: str) -> tuple[Decimal, str] | None:
    """The amount directly following `label` (a regex), e.g. after("Total", t)."""
    m = re.search(rf"(?:{label})[\s:|*]*{MONEY}", text, re.IGNORECASE)
    return from_match(m) if m else None


def amounts_in(text: str) -> set[Decimal]:
    return {found[0] for m in MONEY_RE.finditer(text) if (found := from_match(m))}

"""Rule/template-based parser for bank & card transaction alerts.

These emails are consistently formatted, so we extract amount + currency +
direction + merchant + card last-4 + date with regex — no LLM needed (high
confidence, fully local). Emails that don't yield an amount, or that show no
"bank-ness" signal, return None and are left for the Phase 5 LLM fallback.

This is intentionally conservative and easy to extend: when a real alert doesn't
parse, add/adjust a pattern here. The body is passed in by the caller, parsed,
and never stored (constraint #5).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation


@dataclass
class ParsedTransaction:
    amount: Decimal
    currency: str
    direction: str  # "debit" (out) | "credit" (in)
    merchant_raw: str | None
    txn_date: datetime | None
    card_last4: str | None
    confidence: float
    parser: str  # which rule/bank matched, for audit


# Substring (in the sender address) -> canonical bank name. Add real domains as
# they appear in your inbox; this list is a best-effort starting point.
KNOWN_BANK_SENDERS: dict[str, str] = {
    "maybank2u": "Maybank",
    "maybank": "Maybank",
    "cimb": "CIMB",
    "tngdigital": "Touch 'n Go",
    "touchngo": "Touch 'n Go",
    "hongleong": "Hong Leong",
    "hlb": "Hong Leong",
    "publicbank": "Public Bank",
    "pbebank": "Public Bank",
    "rhbgroup": "RHB",
    "rhb": "RHB",
    "ambank": "AmBank",
    "ambankgroup": "AmBank",
    "bankislam": "Bank Islam",
    "uob": "UOB",
    "ocbc": "OCBC",
    "hsbc": "HSBC",
    "standardchartered": "StanChart",
}

_CURRENCY_MAP = {"rm": "MYR", "myr": "MYR", "usd": "USD", "us$": "USD", "$": "USD"}

# A currency token immediately followed by a 2-decimal amount.
_AMOUNT_RE = re.compile(
    r"(RM|MYR|USD|US\$|\$)\s*([0-9][0-9,]*\.[0-9]{2})", re.IGNORECASE
)
# Amounts we must NOT treat as the transaction value (balances, limits, rewards).
_AMOUNT_EXCLUDE_CONTEXT = re.compile(
    r"(balance|available|limit|reward|points?|cashback\s+earned)", re.IGNORECASE
)
# Words that strongly indicate the amount IS the transaction value.
_AMOUNT_INCLUDE_CONTEXT = re.compile(
    r"(spent|paid|debited|charged|purchase|payment|transaction|amount|deducted|"
    r"withdrawn|received|credited|refund)",
    re.IGNORECASE,
)

_DEBIT_RE = re.compile(
    r"\b(spent|paid|debited|purchase|payment|charged|withdrawn|transaction|"
    r"deducted|deduction)\b",
    re.IGNORECASE,
)
_CREDIT_RE = re.compile(
    r"\b(received|credited|refund(?:ed)?|deposit|reversal|incoming|cashback)\b",
    re.IGNORECASE,
)

_LAST4_RES = [
    re.compile(r"ending(?:\s+in)?\s*[:#]?\s*(\d{4})", re.IGNORECASE),
    re.compile(r"card(?:\s*(?:no\.?|number))?\s*[:#]?\s*(?:\*+|x+|\d+)?[\s-]*(\d{4})\b", re.IGNORECASE),
    re.compile(r"(?:\*{2,}|x{2,})\s*[-]?\s*(\d{4})", re.IGNORECASE),
]

_MONTHS = {
    m: i
    for i, m in enumerate(
        [
            "jan", "feb", "mar", "apr", "may", "jun",
            "jul", "aug", "sep", "oct", "nov", "dec",
        ],
        start=1,
    )
}
_DATE_NUMERIC = re.compile(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})\b")  # D/M/Y (MY)
_DATE_TEXT = re.compile(r"\b(\d{1,2})\s+([A-Za-z]{3,9})\s+(\d{4})\b")

_MERCHANT_RES = [
    re.compile(r"merchant\s*[:\-]\s*([^\n\r]{2,48})", re.IGNORECASE),
    re.compile(r"\bat\s+([A-Z0-9][A-Za-z0-9 &*.\-']{2,40})"),
    re.compile(r"\bto\s+([A-Z0-9][A-Za-z0-9 &*.\-']{2,40})"),
]
# Trim a captured merchant at these trailing connectors.
_MERCHANT_TRIM = re.compile(r"\s+\b(on|for|using|with|via|dated?|at)\b.*$", re.IGNORECASE)


def identify_bank(from_address: str | None) -> str | None:
    if not from_address:
        return None
    addr = from_address.lower()
    for needle, name in KNOWN_BANK_SENDERS.items():
        if needle in addr:
            return name
    return None


def _to_decimal(raw: str) -> Decimal | None:
    try:
        return Decimal(raw.replace(",", "").replace(" ", ""))
    except (InvalidOperation, ValueError):
        return None


def _find_amount(text: str) -> tuple[Decimal, str] | None:
    candidates: list[tuple[int, Decimal, str]] = []  # (priority, amount, currency)
    for m in _AMOUNT_RE.finditer(text):
        before = text[max(0, m.start() - 30) : m.start()]
        if _AMOUNT_EXCLUDE_CONTEXT.search(before):
            continue  # skip balances/limits/rewards
        amount = _to_decimal(m.group(2))
        if amount is None or amount <= 0:
            continue
        currency = _CURRENCY_MAP.get(m.group(1).lower(), "MYR")
        # Prioritise amounts sitting next to a transaction verb.
        window = text[max(0, m.start() - 30) : m.end() + 10]
        priority = 0 if _AMOUNT_INCLUDE_CONTEXT.search(window) else 1
        candidates.append((priority, amount, currency))
    if not candidates:
        return None
    candidates.sort(key=lambda c: c[0])  # transaction-context first, else first seen
    _, amount, currency = candidates[0]
    return amount, currency


def _find_last4(text: str) -> str | None:
    for rex in _LAST4_RES:
        m = rex.search(text)
        if m:
            return m.group(1)
    return None


def _find_date(text: str) -> datetime | None:
    m = _DATE_TEXT.search(text)
    if m:
        day, mon, year = int(m.group(1)), _MONTHS.get(m.group(2)[:3].lower()), int(m.group(3))
        if mon:
            try:
                return datetime(year, mon, day, tzinfo=timezone.utc)
            except ValueError:
                pass
    m = _DATE_NUMERIC.search(text)
    if m:
        day, mon, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if year < 100:
            year += 2000
        try:
            return datetime(year, mon, day, tzinfo=timezone.utc)  # MY convention: D/M/Y
        except ValueError:
            return None
    return None


def _find_merchant(text: str) -> str | None:
    for rex in _MERCHANT_RES:
        m = rex.search(text)
        if m:
            candidate = m.group(1).strip()
            candidate = _MERCHANT_TRIM.sub("", candidate).strip(" .-")
            if len(candidate) >= 2:
                return candidate
    return None


def parse_bank_alert(
    from_address: str | None,
    subject: str | None,
    body: str | None,
    fallback_date: datetime | None = None,
) -> ParsedTransaction | None:
    """Return a ParsedTransaction if this looks like a bank/card alert, else None."""
    haystack = "\n".join(p for p in (subject, body) if p)
    if not haystack.strip():
        return None

    found = _find_amount(haystack)
    if found is None:
        return None  # no amount -> not a parseable alert
    amount, currency = found

    bank = identify_bank(from_address)
    last4 = _find_last4(haystack)
    has_txn_word = bool(_DEBIT_RE.search(haystack) or _CREDIT_RE.search(haystack))

    # "Bank-ness" gate: avoid turning any email that mentions a price into a
    # transaction. Require a known bank sender, a card last-4, or a clear
    # transaction verb. Otherwise leave it for the LLM fallback (Phase 5).
    if not (bank or last4 or has_txn_word):
        return None

    direction = "credit" if (_CREDIT_RE.search(haystack) and not _DEBIT_RE.search(haystack)) else "debit"
    merchant = _find_merchant(haystack)
    txn_date = _find_date(haystack) or fallback_date

    confidence = 0.5
    if bank:
        confidence += 0.2
    if last4:
        confidence += 0.15
    if merchant:
        confidence += 0.1
    if has_txn_word:
        confidence += 0.05
    confidence = round(min(confidence, 0.98), 2)

    return ParsedTransaction(
        amount=amount,
        currency=currency,
        direction=direction,
        merchant_raw=merchant,
        txn_date=txn_date,
        card_last4=last4,
        confidence=confidence,
        parser=f"bank_rules:{bank or 'generic'}",
    )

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
    # --- Indonesian banks ---
    "klikbca": "BCA",
    "bca.co.id": "BCA",
    "bankmandiri": "Mandiri",
    "mandiri": "Mandiri",
    "bni.co.id": "BNI",
    "bni.id": "BNI",
    "bri.co.id": "BRI",
    "bankbri": "BRI",
    "cimbniaga": "CIMB Niaga",
    "jenius": "Jenius",
    "btpn": "Jenius",
    "permata": "Permata",
    "danamon": "Danamon",
    "ocbcnisp": "OCBC NISP",
}

_CURRENCY_MAP = {
    "rm": "MYR", "myr": "MYR",
    "usd": "USD", "us$": "USD", "$": "USD",
    "rp": "IDR", "idr": "IDR",
}

# Western format: comma thousands, dot decimal (RM1,234.56 / USD 4.99).
_WESTERN_AMOUNT_RE = re.compile(
    r"(RM|MYR|USD|US\$|\$)\s*([0-9][0-9,]*\.[0-9]{2})", re.IGNORECASE
)
# Indonesian format: dot thousands, optional comma decimal (Rp1.234.567,89 / Rp50.000).
_IDR_AMOUNT_RE = re.compile(r"(Rp|IDR)\s*([0-9][0-9.]*(?:,[0-9]{2})?)", re.IGNORECASE)

# Amounts we must NOT treat as the transaction value (balances, limits, rewards).
_AMOUNT_EXCLUDE_CONTEXT = re.compile(
    r"(balance|available|limit|reward|points?|cashback\s+earned|saldo)", re.IGNORECASE
)
# Words that strongly indicate the amount IS the transaction value (EN + ID).
_AMOUNT_INCLUDE_CONTEXT = re.compile(
    r"(spent|paid|debited|charged|purchase|payment|transaction|amount|deducted|"
    r"withdrawn|received|credited|refund|transaksi|pembayaran|pembelian|transfer|"
    r"debet|debit|nominal|jumlah)",
    re.IGNORECASE,
)

# Transaction failed/declined — do NOT create a spend (EN + ID).
_FAILED_RE = re.compile(
    r"\b(failed|declined|unsuccessful|rejected|tidak\s+berhasil|gagal|ditolak)\b",
    re.IGNORECASE,
)

_DEBIT_RE = re.compile(
    r"\b(spent|paid|debited|purchase|payment|charged|withdrawn|transaction|"
    r"deducted|deduction|transaksi|pembayaran|pembelian|penarikan|belanja|"
    r"debet|debit|top\s?up)\b",
    re.IGNORECASE,
)
_CREDIT_RE = re.compile(
    r"\b(received|credited|refund(?:ed)?|deposit|reversal|incoming|cashback|"
    r"diterima|masuk|kredit|setoran)\b",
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
    re.compile(r"(?:merchant|toko|tujuan|penerima)\s*[:\-]\s*([^\n\r]{2,48})", re.IGNORECASE),
    re.compile(r"\b(?:at|di|ke)\s+([A-Z0-9][A-Za-z0-9 &*.\-']{2,40})"),
    re.compile(r"\bto\s+([A-Z0-9][A-Za-z0-9 &*.\-']{2,40})"),
]
# Trim a captured merchant at these trailing connectors (EN + ID).
_MERCHANT_TRIM = re.compile(
    r"\s+\b(on|for|using|with|via|dated?|at|pada|pukul|sebesar|senilai|"
    r"berhasil|sukses|gagal|dengan|dari)\b.*$",
    re.IGNORECASE,
)
# A capture containing any of these is almost certainly sentence/CTA text, not a
# merchant name — reject it (better a null merchant than garbage).
_MERCHANT_STOPWORDS = re.compile(
    r"\b(your|account|akaun|anda|dan|untuk|login|log\s?in|klik|click|semak|"
    r"dapatkan|dapat|please|sila|kindly|http|www|rekening|here)\b",
    re.IGNORECASE,
)


def identify_bank(from_address: str | None) -> str | None:
    if not from_address:
        return None
    addr = from_address.lower()
    for needle, name in KNOWN_BANK_SENDERS.items():
        if needle in addr:
            return name
    return None


def _to_decimal_western(raw: str) -> Decimal | None:
    # comma = thousands, dot = decimal
    try:
        return Decimal(raw.replace(",", "").replace(" ", ""))
    except (InvalidOperation, ValueError):
        return None


def _to_decimal_idr(raw: str) -> Decimal | None:
    # dot = thousands, comma = decimal (Indonesian convention)
    try:
        return Decimal(raw.replace(".", "").replace(",", ".").replace(" ", ""))
    except (InvalidOperation, ValueError):
        return None


def _find_amount(text: str) -> tuple[Decimal, str] | None:
    # (priority, position, amount, currency)
    candidates: list[tuple[int, int, Decimal, str]] = []
    scanners = (
        (_WESTERN_AMOUNT_RE, _to_decimal_western, None),
        (_IDR_AMOUNT_RE, _to_decimal_idr, "IDR"),
    )
    for regex, convert, default_currency in scanners:
        for m in regex.finditer(text):
            before = text[max(0, m.start() - 30) : m.start()]
            if _AMOUNT_EXCLUDE_CONTEXT.search(before):
                continue  # skip balances/limits/rewards/saldo
            amount = convert(m.group(2))
            if amount is None or amount <= 0:
                continue
            currency = _CURRENCY_MAP.get(m.group(1).lower(), default_currency or "MYR")
            # Prioritise amounts sitting next to a transaction verb.
            window = text[max(0, m.start() - 30) : m.end() + 10]
            priority = 0 if _AMOUNT_INCLUDE_CONTEXT.search(window) else 1
            candidates.append((priority, m.start(), amount, currency))
    if not candidates:
        return None
    candidates.sort(key=lambda c: (c[0], c[1]))  # transaction-context first, else first seen
    _, _, amount, currency = candidates[0]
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
        if not m:
            continue
        candidate = m.group(1).strip()
        candidate = _MERCHANT_TRIM.sub("", candidate).strip(" .-")
        # Reject sentence/CTA fragments and over-long captures.
        if len(candidate) < 2 or len(candidate) > 35:
            continue
        if _MERCHANT_STOPWORDS.search(candidate):
            continue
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

    # A failed/declined/"tidak berhasil" alert is not a spend — skip it so it
    # never becomes a transaction (leave it unmatched).
    if _FAILED_RE.search(haystack):
        return None

    found = _find_amount(haystack)
    if found is None:
        return None  # no amount -> not a parseable alert
    amount, currency = found

    bank = identify_bank(from_address)
    last4 = _find_last4(haystack)
    has_txn_word = bool(_DEBIT_RE.search(haystack) or _CREDIT_RE.search(haystack))

    # "Bank-ness" gate: only the rule parser's job is KNOWN bank/card alerts.
    # Require a known bank sender or a card last-4. A mere spend-ish word isn't
    # enough — receipts/promos (Shopee, app subscriptions, etc.) must fall
    # through to the Phase 5 LLM parser instead of being force-fit here.
    if not (bank or last4):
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

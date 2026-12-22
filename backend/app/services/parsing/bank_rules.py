"""Rule-based parsing: one small template per sender whose format is known.

Fully local, no LLM. Each email ends in one of three ways:
  ParsedTransaction - a real movement of money
  IGNORE            - understood, and not one: failed payments, promotions, free
                      trials, and wallet statements/top-ups that only repeat money
                      counted elsewhere
  None              - unknown format, left for the LLM fallback

Telling IGNORE from None matters: marketing from known merchants used to be
turned into spending, and wallet statements double-counted every ride.

To support a new sender, add a template and a test in tests/test_parsing.py.
Bump PARSER_VERSION whenever results can change: the next sync then re-reads
older emails and repairs their transactions.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal

from app.services.parsing import money

PARSER_VERSION = 3

IGNORE = "ignore"


@dataclass
class ParsedTransaction:
    amount: Decimal
    currency: str
    direction: str  # "debit" (out) | "credit" (in)
    merchant_raw: str | None
    txn_date: datetime | None
    card_last4: str | None
    confidence: float
    parser: str  # "<sender>:<template>"; the prefix also drives reconciliation
    source: str = "receipt"  # "receipt" | "bank_alert"
    category: str | None = None  # only when the template is certain


Outcome = ParsedTransaction | str | None

_REFUND = re.compile(r"\b(?:refund(?:ed)?|reversal|pengembalian dana)\b", re.I)

# --- shared field helpers --------------------------------------------------

_MONTHS = {m: i for i, m in enumerate(
    "jan feb mar apr may jun jul aug sep oct nov dec".split(), start=1)}
_MONTHS |= {"mei": 5, "agu": 8, "okt": 10, "des": 12}  # Indonesian
_TIME = r"(?:[ ,T]+(\d{1,2}):(\d{2}))?"
_DMY_TEXT = re.compile(rf"\b(\d{{1,2}}) ([A-Za-z]{{3,9}}) (\d{{4}}|\d{{2}})\b{_TIME}")
_MDY_TEXT = re.compile(rf"\b([A-Za-z]{{3,9}}) (\d{{1,2}}), (\d{{4}})\b{_TIME}")
_DMY_NUM = re.compile(rf"\b(\d{{1,2}})[/-](\d{{1,2}})[/-](\d{{4}})\b{_TIME}")
_LAST4 = re.compile(
    r"(?:ending(?: in)?|\*{2,}|x{4}|mastercard|visa|account)[\s*x:-]*(\d{4})\b(?![\d ]*\d{4})", re.I)


def find_date(text: str) -> datetime | None:
    """First valid date in the text (day-first for numeric dates, as in MY/ID)."""
    found = []
    for rex, order in ((_DMY_TEXT, "dmy"), (_MDY_TEXT, "mdy"), (_DMY_NUM, "dmy")):
        for m in rex.finditer(text):
            a, b, year, hour, minute = m.groups()
            day, month = (a, b) if order == "dmy" else (b, a)
            month_no = int(month) if month.isdigit() else _MONTHS.get(month[:3].lower())
            try:
                when = datetime(int(year) + (2000 if len(year) == 2 else 0), month_no or 0,
                                int(day), int(hour or 0), int(minute or 0), tzinfo=timezone.utc)
            except ValueError:
                continue
            found.append((m.start(), when))
            break
    return min(found)[1] if found else None


def find_last4(text: str) -> str | None:
    m = _LAST4.search(text)
    return m.group(1) if m else None


def sender_parts(from_address: str | None) -> tuple[str, str]:
    """('Discord', 'noreply@discord.com') from 'Discord <noreply@discord.com>'."""
    raw = (from_address or "").strip()
    m = re.match(r'^\s*"?(.*?)"?\s*<([^>]+)>\s*$', raw)
    return (m.group(1).strip(), m.group(2).lower()) if m else ("", raw.lower())


@dataclass
class Email:
    name: str
    address: str
    subject: str
    text: str  # subject + body
    fallback_date: datetime | None

    def txn(self, found: tuple[Decimal, str] | None, merchant: str | None, parser: str,
            **kw) -> Outcome:
        if found is None:
            return None  # right sender, unfamiliar layout: let the LLM look
        amount, currency = found
        if amount <= 0:
            return IGNORE  # free trial, 100% discount
        date = kw.pop("date", None) or find_date(self.text)
        # A date far from delivery is something else (renewal, expiry, promo).
        if date and self.fallback_date and abs((date - self.fallback_date).days) > 5:
            date = None
        return ParsedTransaction(
            amount=amount, currency=currency, merchant_raw=merchant and merchant.strip(),
            txn_date=date or self.fallback_date, card_last4=find_last4(self.text),
            parser=parser, **{"direction": "credit" if _REFUND.search(self.subject) else "debit",
                              "confidence": 0.95, **kw})


def _field(label: str, text: str) -> str | None:
    m = re.search(rf"(?:{label})[\s|]*:[\s|]*([^\n|]+)", text, re.I)
    return m.group(1).strip() if m else None


# --- templates -------------------------------------------------------------

def _grab(e: Email) -> Outcome:
    # Daily statement: repeats payments that each have their own receipt.
    if "statement" in e.subject.lower():
        return IGNORE
    paid = re.search(r"(?:made a payment to|pembayaran ke) (.+)", e.subject, re.I)
    if paid:
        payee = _field("Payment to", e.text) or paid.group(1)
        return e.txn(money.after(r"\bTotal", e.text), re.sub(r"[^\w\s&'.()/-]", "", payee), "grab:pay")
    if "receipt" not in e.subject.lower():
        return IGNORE  # everything else from Grab is marketing
    total = money.after(r"\bTotal(?: Paid| \(INCL\. TAX\))?", e.text)
    shop = _field("Order location|Pesanan Dari|Restaurant|Store", e.text)
    if shop:
        shop = re.split(r" - |, ", shop)[0]
        mart = re.search(r"Grab ?Mart", e.text, re.I)
        return e.txn(total, shop, "grab:mart" if mart else "grab:food",
                     category="Groceries" if mart else "Food & Dining")
    if re.search(r"your ride|perjalanan|Picked up|Dijemput", e.text, re.I):
        return e.txn(total, "Grab", "grab:ride", category="Transport")
    return e.txn(total, "Grab", "grab:other", confidence=0.6)


def _google_play(e: Email) -> Outcome:
    if "receipt" not in e.subject.lower():
        return IGNORE  # declined, cancelled, price-change notices
    item = re.search(r"Item\s+Price\s+(.+?)\s+(?:RM|MYR|Rp|IDR|USD|US\$|\$)\s*\d", e.text, re.S)
    app = re.findall(r"\(([^()]+)\)", item.group(1)) if item else None
    maker = re.search(r"(?:purchase|subscription) from (.+?) on\s+Google", e.text, re.S)
    merchant = app[-1] if app else maker.group(1) if maker else "Google Play"
    ordered = re.search(r"Order date:\s*(.+)", e.text)
    return e.txn(money.after(r"\bTotal", e.text), " ".join(merchant.split()), "google:play",
                 date=find_date(ordered.group(1)) if ordered else None)


def _bca(e: Email) -> Outcome:
    if not e.address.startswith("pasporbca"):
        return IGNORE  # newsletters, e-statement notices
    if re.search(r"tidak berhasil|gagal", e.subject, re.I):
        return IGNORE
    merchant = _field("Merchant", e.text)
    # Loading GrabPay is moving money; the rides it pays for are counted.
    topup = bool(merchant and re.match(r"grabpay", merchant, re.I))
    waktu = _field("Waktu", e.text)
    card = re.search(r"Nomor Kartu[\sX:|]*(\d{4})\b", e.text, re.I)
    result = e.txn(money.after("Nilai Transaksi", e.text), "GrabPay top-up" if topup else merchant,
                   "bca:debit", source="bank_alert", category="Transfers" if topup else None,
                   date=find_date(waktu) if waktu else None)
    if isinstance(result, ParsedTransaction) and card:
        result.card_last4 = card.group(1)
    return result


def _mybca(e: Email) -> Outcome:
    """myBCA app: QRIS payments, virtual accounts (bills, wallets), transfers.
    Transfer fees (IDR 2,500) are left out so the amount still matches a receipt."""
    if not re.search(r"journal|jurnal", e.subject, re.I):
        return IGNORE  # marketing, notices
    status = _field("Status", e.text)
    if status and not re.match(r"success|berhasil", status, re.I):
        return IGNORE
    when = _field("Transaction Date", e.text)
    amount = money.after(r"Total Payment|\bAmount", e.text)
    common = {"source": "bank_alert", "date": find_date(when) if when else None}
    if shop := _field("Payment to", e.text):
        return e.txn(amount, shop, "bca:qris", **common)
    if company := _field("Company/Product Name", e.text):
        product = company.split("/")[-1].strip()
        if re.fullmatch(r"gopay|ovo|dana|shopeepay|linkaja", product, re.I):
            # What the wallet is then spent on never reaches Gmail, so ask.
            return e.txn(amount, f"{product} top-up", "bca:topup", confidence=0.5, category="Transfers", **common)
        return e.txn(amount, product, "bca:va", **common)
    payee = _field("Beneficiary Name", e.text)
    if not payee:
        return None
    own_name = re.search(r"^\W*(?:Hello|Hi) ([^,\n]+),", e.text, re.M)
    if payee.upper() == "WISE" or (own_name and payee.upper() == own_name.group(1).strip().upper()):
        return e.txn(amount, payee, "bca:own", category="Transfers", **common)
    if re.search(r"X{5}", payee):  # the bank masked the name
        payee = f"Transfer to {_field('Beneficiary Bank', e.text) or 'bank account'}"
    # Lunch money or a purchase? Only the user knows, so it goes to review.
    return e.txn(amount, payee, "bca:transfer", confidence=0.5, **common)


def _wise(e: Email) -> Outcome:
    # The user's own money changing currency; the bank alert already covers it.
    if re.search(r"is now in your account", e.text, re.I):
        return IGNORE
    return None if re.search(r"transfer|spent|paid", e.subject, re.I) else IGNORE


def _foodpanda(e: Email) -> Outcome:
    # One order sends several emails; only the final receipt has "Shop: Name:".
    shop = re.search(r"\bShop\s*:?\s*Name\s*:\s*([^\n|]+)", e.text)
    if not shop:
        return IGNORE
    cancelled = re.search(r"cancell?ed", e.subject, re.I)
    # A cancellation repeats the receipt with negative amounts: money back.
    total = money.after("Order total", re.sub(r"\b(RM|MYR) ?-(?=\d)", r"\1 ", e.text) if cancelled else e.text)
    return e.txn(total, re.sub(r"\s*\([^()]*\)\s*$", "", shop.group(1)), "foodpanda:order",
                 category="Food & Dining", direction="credit" if cancelled else "debit")


def _preply(e: Email) -> Outcome:
    if not re.search(r"has been renewed", e.subject, re.I):
        return IGNORE  # messages, lesson reminders, failed renewals
    return e.txn(money.after("Price per month", e.text), "Preply", "preply:renewal", category="Education")


def _bill_notice(e: Email) -> Outcome:
    return IGNORE  # "your bill is ready"; paying it sends a bank alert


def _maybank(e: Email) -> Outcome:
    if re.search(r"You have received", e.text, re.I):
        return e.txn(money.after("You have received", e.text), "Incoming transfer",
                     "maybank:received", direction="credit", source="bank_alert", category="Income")
    paid = re.search(
        rf"successfully (?:paid|transferred) {money.MONEY} to (?P<payee>.+?)(?: \(| Maybank| account|\.|\n)",
        e.text, re.I)
    if paid:
        return e.txn(money.from_match(paid), paid.group("payee"), "maybank:paid", source="bank_alert")
    return None


def _steam(e: Email) -> Outcome:
    # Count money entering the Steam wallet, not games later bought with it.
    funds = re.search(rf"{money.MONEY} has been added to your Steam Wallet", e.text, re.I)
    if funds:
        return e.txn(money.from_match(funds), "Steam", "steam:funds", category="Entertainment")
    if re.search(r"from your Steam Wallet", e.text, re.I):
        return IGNORE
    return None if re.search(r"purchase|receipt", e.subject, re.I) else IGNORE


def _2c2p(e: Email) -> Outcome:
    m = re.search(rf"payment of {money.MONEY} to (?P<payee>[^\n]+?)(?: Here are|\n|$)", e.text, re.I)
    return e.txn(money.from_match(m), m.group("payee"), "2c2p:receipt", source="bank_alert") if m else None


# "Your Acme receipt [#1-2]", "Your receipt from Acme #1-2": Stripe's formats,
# used by thousands of small merchants on their own domains.
_STRIPE = re.compile(r"^Your (?:receipt from (.+?)|(.+?) receipt) \[?#\d", re.I)


def _stripe(e: Email) -> Outcome:
    m = _STRIPE.match(e.subject)
    return e.txn(money.after(r"Amount paid|You paid|Total", e.text), m.group(1) or m.group(2), "stripe:receipt")


# Sender domain -> template. Matched on whole domain labels, not substrings.
_TEMPLATES: dict[str, Callable[[Email], Outcome]] = {
    "grab.com": _grab, "google.com": _google_play, "klikbca.com": _bca,
    "bca.co.id": _mybca, "wise.com": _wise,
    "foodpanda.my": _foodpanda, "preply.com": _preply, "time.com.my": _bill_notice,
    "maybank.com.my": _maybank, "maybank2u.com.my": _maybank,
    "steampowered.com": _steam, "2c2p.com": _2c2p,
}

# --- generic fallback ------------------------------------------------------

_FAILED = re.compile(
    r"\b(?:declined|unsuccessful|payment failed|failed payment|tidak berhasil|gagal|ditolak|(?:didn|couldn|wasn).t (?:go through|renew|process\w*|be processed))\b", re.I)
_PROMO = re.compile(
    r"\d+ ?% ?(?:off|discount|diskon)|\b(?:up to|save|deals?|sale|promo|voucher|free|discount|diskon|"
    r"rewards?|now available|wishlist|last[- ]minute|don.t miss|newsletter|off)\b", re.I)
_RECEIPT_SUBJECT = re.compile(
    r"\b(?:e-?receipt|receipt|resit|invoice|payment (?:was )?(?:succeeded|successful|received|confirmation)|"
    r"order confirm\w*|order (?:has been |was )?received|been funded|bukti pembayaran|struk)\b", re.I)
_MARKETING_SENDER = re.compile(r"(?:^|[.@])(?:newsletters?|promo|marketing|emailmarket|edm|news|offers?)[.@]", re.I)


def _generic(e: Email) -> Outcome:
    if _FAILED.search(e.subject) or _MARKETING_SENDER.search(e.address):
        return IGNORE
    if not _RECEIPT_SUBJECT.search(e.subject):
        return IGNORE if _PROMO.search(e.subject) else None
    # "Subtotal" can't match \bTotal; ordered from most to least specific.
    for label in (r"Grand Total", r"Amount (?:paid|charged)|Total (?:paid|charged|pembayaran|bayar)", r"\bTotal(?: amount)?"):
        found = money.after(label, e.text)
        if found:
            break
    else:
        return None
    brand = e.name or e.address.split("@")[-1].split(".")[-2].capitalize()
    return e.txn(found, brand, "generic:receipt", confidence=0.8)


def parse_transaction_email(*args, **kwargs) -> Outcome:
    result, text = _parse(*args, **kwargs)
    # Without an amount there is nothing for the LLM to find, so don't send it.
    return IGNORE if result is None and not money.amounts_in(text) else result


def _parse(
    from_address: str | None,
    subject: str | None,
    body: str | None,
    fallback_date: datetime | None = None,
) -> tuple[Outcome, str]:
    name, address = sender_parts(from_address)
    subject = (subject or "").strip()
    if fallback_date and not fallback_date.tzinfo:
        fallback_date = fallback_date.replace(tzinfo=timezone.utc)
    # "TOTAL (RM) 290.85" -> "TOTAL RM 290.85"
    body = re.sub(r"\((RM|MYR|IDR|Rp|USD)\)", r"\1", body or "")
    e = Email(name, address, subject, f"{subject}\n{body}", fallback_date)
    domain = address.split("@")[-1]
    for known, template in _TEMPLATES.items():
        if domain == known or domain.endswith("." + known):
            if template is _google_play and "googleplay" not in address:
                break
            return template(e), e.text
    if _STRIPE.match(subject):
        return _stripe(e), e.text
    return _generic(e), e.text

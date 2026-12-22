"""PII redaction - runs on ALL email text before it is sent to an LLM.

Hard constraint #3: card digits, phone numbers, emails, addresses and people's
names never leave the machine. Amounts, dates and shop names are kept because
the model needs them. Only per-type counts are logged, never values.

Best effort by nature, so it leans towards over-redacting. Links are removed
entirely: receipts embed signed URLs that open the order without a login.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_URL = re.compile(r"(?:https?://|www\.)\S+", re.I)
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
_CARD = re.compile(r"\b(?:\d[ -]?){13,19}\b")
# Separators exclude "." and "," so amounts can never be swallowed.
_NUMBER = re.compile(r"(?<!\d)\+?\d[\d ()-]{5,}\d(?!\d)")
_DATE = re.compile(r"\d{1,2}-\d{1,2}-\d{4}|\d{4}-\d{2}-\d{2}")

# "Hi Jane Doe," / "Yth. Bapak/Ibu JANE DOE," / "Issued to J.Doe"
_PERSON = re.compile(
    r"(\b(?:Hi|Hey|Hello|Dear|Halo|Yth\.?(?: Bapak/Ibu| Bpk/Ibu)?|Passenger|Ordered by|Issued to|"
    r"Diterbitkan (?:untuk|oleh)(?: Pengemudi)?|(?:issued by the )?driver|Penerima|Recipient|"
    r"Ship(?:ping)? to|Bill(?:ed)? to|Customer(?: name)?|Name|Nama)\b[ \t:|]*\n?[ \t]*)"
    r"([^\W\d_][\w.'-]*(?: [^\W\d_][\w.'-]*){0,5})", re.I)
_PLACE = re.compile(
    r"((?:Delivery (?:location|address)|Lokasi Pengantaran|Shipping address|Billing address|"
    r"Alamat|Address|Deliver(?:ed|y)? to)[ \t:|]*\n?)([^\n]+)", re.I)
_STREET = re.compile(
    r"[^\n,:|]*\b(?:Jalan|Jln|Jl|Lorong|Taman|Blok|Block|Residence|Kondominium|Apartment|Street|Avenue)\b[^\n|]*",
    re.I)
# Greetings followed by an ordinary word ("Dear Customer") aren't names.
_NOT_NAMES = {"customer", "valued", "there", "user", "nasabah", "goodfriends", "all", "friend", "rate", "is", "for"}


@dataclass
class RedactionSummary:
    counts: dict[str, int] = field(default_factory=dict)

    @property
    def total(self) -> int:
        return sum(self.counts.values())


def account_name_variants(email: str | None, full_name: str = "") -> list[str]:
    """Names to mask: the configured full name, its words, and the words of the
    account's email address ("jane.doe@..." -> jane, doe)."""
    words = re.split(r"[^\w]+", full_name) + re.split(r"[\W\d_]+", (email or "").split("@")[0])
    return [n for n in dict.fromkeys([full_name.strip(), *words]) if len(n) >= 3]


def redact(text: str, names: list[str] | None = None) -> tuple[str, RedactionSummary]:
    summary = RedactionSummary()

    def sub(kind: str, rex: re.Pattern, repl) -> None:
        nonlocal text
        hits = 0

        def one(m: re.Match) -> str:
            nonlocal hits
            out = repl(m) if callable(repl) else repl
            hits += out != m.group(0)
            return out

        text = rex.sub(one, text)
        if hits:
            summary.counts[kind] = summary.counts.get(kind, 0) + hits

    def person(m: re.Match) -> str:
        return m.group(0) if m.group(2).split()[0].lower() in _NOT_NAMES else m.group(1) + "[NAME]"

    def number(m: re.Match) -> str:
        if _DATE.fullmatch(m.group(0).split(" ")[0]):
            return m.group(0)
        return "[NUMBER]" if sum(c.isdigit() for c in m.group(0)) >= 7 else m.group(0)

    sub("url", _URL, "[LINK]")
    sub("email", _EMAIL, "[EMAIL]")
    sub("name", _PERSON, person)
    for name in sorted(names or [], key=len, reverse=True):
        sub("name", re.compile(rf"(?<![^\W_]){re.escape(name)}(?![^\W_])", re.I), "[NAME]")
    sub("address", _PLACE, lambda m: m.group(1) + "[ADDRESS]")
    sub("address", _STREET, "[ADDRESS]")
    sub("card", _CARD, "[CARD]")
    sub("number", _NUMBER, number)
    return text, summary

"""PII redaction — runs on email text BEFORE it is sent to a third-party LLM.

Hard constraint #3: card digits, phone numbers, emails, IDs, and the account
holder's name must be masked before leaving the machine. We deliberately keep
amounts, currencies, dates and merchant names intact (the LLM needs them).

We log only *that* redaction happened and per-type counts — never the values.
This is regex-based best-effort: it favours over-redaction (masking a real
order number) over under-redaction (leaking a card). Names/addresses can't be
fully caught by regex, so we also mask any names explicitly passed in (e.g. the
connected account's name/email).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# Order matters: longer/more-specific patterns first so they win.
_EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
# 13-19 digits, optionally grouped by spaces/dashes (card PANs). Keep last 4.
_CARD_RE = re.compile(r"\b(?:\d[ -]?){13,19}\b")
# Phones / account / order / ID numbers: a digit run using only space, dash,
# parens or + as separators (NOT "." or "," — those guard amounts like 48.00),
# then we keep it only if it contains >= 7 digits. This single rule covers
# separated phones, bare account/order numbers and NRIC/KTP-style IDs without
# ever spanning across a decimal amount.
_NUMBER_RE = re.compile(r"(?<!\d)\+?\d[\d ()-]{5,}\d(?!\d)")
_MIN_NUMBER_DIGITS = 7


@dataclass
class RedactionSummary:
    counts: dict[str, int] = field(default_factory=dict)

    def bump(self, kind: str, n: int) -> None:
        if n:
            self.counts[kind] = self.counts.get(kind, 0) + n

    @property
    def total(self) -> int:
        return sum(self.counts.values())


def _mask_card(m: re.Match) -> str:
    digits = re.sub(r"\D", "", m.group(0))
    return f"[CARD ****{digits[-4:]}]" if len(digits) >= 4 else "[CARD]"


def redact(text: str, names: list[str] | None = None) -> tuple[str, RedactionSummary]:
    """Return (redacted_text, summary). `names` are extra literals to mask
    (e.g. the account holder's name), matched case-insensitively."""
    summary = RedactionSummary()

    # Explicit names first (before email masking removes address fragments).
    for name in names or []:
        name = name.strip()
        if len(name) < 3:
            continue
        pattern = re.compile(re.escape(name), re.IGNORECASE)
        text, n = pattern.subn("[NAME]", text)
        summary.bump("name", n)

    text, n = _EMAIL_RE.subn("[EMAIL]", text)
    summary.bump("email", n)

    cards = 0

    def _card_sub(m: re.Match) -> str:
        nonlocal cards
        cards += 1
        return _mask_card(m)

    text = _CARD_RE.sub(_card_sub, text)
    summary.bump("card", cards)

    numbers = 0

    def _number_sub(m: re.Match) -> str:
        nonlocal numbers
        if sum(c.isdigit() for c in m.group(0)) < _MIN_NUMBER_DIGITS:
            return m.group(0)  # too short to be sensitive (keep, e.g. amounts)
        numbers += 1
        return "[NUMBER]"

    text = _NUMBER_RE.sub(_number_sub, text)
    summary.bump("number", numbers)

    return text, summary

"""Merchant normalization: many raw descriptors -> one readable name."""

from __future__ import annotations

import re

# First match wins. Matched on word boundaries so "Digital" isn't "Digi".
_CANONICAL: list[tuple[str, str]] = [
    ("GrabPay top-up", r"^grabpay"),
    ("Grab", r"^grab(?:\s*\*.*| malaysia| ?taxi)?$"),
    ("Google Play", r"^google(?:\s+google)?\s*\*?(?:\s*play)?$"),
    ("TIME Internet", r"^(?:tt ?dotcom|time ?dotcom)\b"),
    ("TNB", r"\b(?:my ?)?tnb\b|\btenaga nasional\b"),
    ("GoPay top-up", r"^gopay top"),
    ("Digi", r"^digi\b"),
    ("ChatGPT", r"\bchatgpt\b"),
    ("OpenAI", r"\bopenai\b"),
    ("YouTube", r"\byoutube\b"),
    ("Instagram", r"\binstagram\b"),
    ("Truecaller", r"\btruecaller\b"),
    ("LinkedIn", r"\blinkedin\b"),
    ("Steam", r"^steam\b"),
    ("Shopee", r"\bshopee"),
    ("Lazada", r"\blazada"),
    ("Tokopedia", r"\btokopedia"),
    ("Foodpanda", r"\bfood ?panda"),
    ("Touch 'n Go", r"\btouch ?'?n'? ?go\b|\btngd?\b"),
    ("7-Eleven", r"\b7[ -]?eleven\b"),
    ("Nando's", r"\bnando.?s\b"),
    ("McDonald's", r"\bmcdonald.?s\b"),
    ("Netflix", r"\bnetflix\b"),
    ("Spotify", r"\bspotify\b"),
    ("Discord", r"\bdiscord\b"),
]
_RULES = [(name, re.compile(rx, re.I)) for name, rx in _CANONICAL]

# Card networks prefix the shop with the processor: "GOOGLE*INSTAGRAM".
_PROCESSOR = re.compile(r"^(?:google(?: google)?|paypal|sq|sp|stripe|ipay88)\s*\*\s*(?=\S)|^google (?!play|one|cloud|workspace|storage|ads)(?=\w)", re.I)
_LEGAL = re.compile(
    r"\b(?:sdn\.? ?bhd|bhd|pte\.? ?ltd|ltd|inc|llc|gmbh|tbk|opco|lda)\b\.?.*$|^pt\s+", re.I)
_CODE = re.compile(r"\*\s*\S*\d\S*|#\s*\d+|\b\d{4,}\b")


def normalize_merchant(raw: str | None) -> str | None:
    if not raw or not raw.strip():
        return None
    text = _PROCESSOR.sub("", " ".join(raw.split()))
    for name, rex in _RULES:
        if rex.search(text):
            return name
    cleaned = _CODE.sub(" ", _LEGAL.sub("", text))
    cleaned = " ".join(cleaned.split()).strip(" -.,*/")
    if not cleaned:
        return text[:256]
    # Only fix shouting; mixed-case names are already how the shop writes them.
    if cleaned.isupper() and len(cleaned) > 4:
        cleaned = " ".join(w.capitalize() for w in cleaned.split())
    return cleaned[:256]

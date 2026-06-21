"""Merchant normalization.

Maps raw merchant strings (`GRAB* 1234`, `GRAB MALAYSIA`, `7-ELEVEN #221`) to a
single canonical name (`Grab`, `7-Eleven`). This is a first pass — deliberately
small and rule-based; it grows as real merchant strings show up. The goal is
just to collapse obvious variants so dashboards/aggregation aren't fragmented.
"""

from __future__ import annotations

import re

# Canonical name -> regex that identifies the merchant in a raw string.
# Ordered: first match wins.
_CANONICAL_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("Grab", re.compile(r"\bgrab\b", re.I)),
    ("Shopee", re.compile(r"\bshopee\b", re.I)),
    ("Lazada", re.compile(r"\blazada\b", re.I)),
    ("Foodpanda", re.compile(r"\bfood\s*panda\b", re.I)),
    ("Touch 'n Go", re.compile(r"touch\s*'?\s*n\s*go|\btng\b|\btngd\b", re.I)),
    ("7-Eleven", re.compile(r"7[\s-]*eleven|7-11", re.I)),
    ("Lalamove", re.compile(r"\blalamove\b", re.I)),
    ("Netflix", re.compile(r"\bnetflix\b", re.I)),
    ("Spotify", re.compile(r"\bspotify\b", re.I)),
    ("Apple", re.compile(r"\bapple\.com|\bapple\b", re.I)),
    ("Google", re.compile(r"\bgoogle\b", re.I)),
    ("Shell", re.compile(r"\bshell\b", re.I)),
    ("Petronas", re.compile(r"\bpetronas\b|\bpetron\b", re.I)),
]

# Noise tokens commonly appended to card-network merchant descriptors.
_NOISE = re.compile(
    r"""
    \*\s*\d+            # GRAB* 1234
    | \#\s*\d+          # store numbers: #221
    | \b\d{4,}\b        # long digit runs (terminal ids)
    | \b(?:sdn\s+bhd|bhd|pte\s+ltd|ltd|inc|llc|enterprise|trading)\b
    | \bmalaysia\b | \bkuala\s+lumpur\b | \bkl\b | \bmy\b
    """,
    re.I | re.X,
)


def normalize_merchant(raw: str | None) -> str | None:
    if not raw:
        return None
    text = raw.strip()

    for canonical, pattern in _CANONICAL_PATTERNS:
        if pattern.search(text):
            return canonical

    # Generic cleanup: strip noise, collapse whitespace, Title Case.
    cleaned = _NOISE.sub(" ", text)
    cleaned = re.sub(r"[^A-Za-z0-9&'.\- ]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" -.")
    if not cleaned:
        return text.strip() or None
    # Title-case but keep all-caps acronyms readable.
    return " ".join(w if w.isupper() and len(w) <= 4 else w.capitalize() for w in cleaned.split())

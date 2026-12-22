"""Turn a Gmail message payload into text for the parser.

Used transiently: the text is parsed, then discarded - never stored or logged
(constraint #5).

The HTML part wins when there is one. Several real senders ship a useless
text/plain part (BCA's is literally "-", Steam's omits the amount), so
preferring plain text made their transactions invisible to every parser.
"""

from __future__ import annotations

import base64
import html as html_module
import re

_DROP = re.compile(r"(?is)<(script|style|head|title)\b.*?</\1\s*>|<!--.*?-->")
_BLOCK = re.compile(r"(?i)</?(?:p|div|tr|td|th|table|li|ul|h[1-6]|br)\b[^>]*>")
_TAG = re.compile(r"<[^>]+>")
_INVISIBLE = re.compile("[\u034f\u200b-\u200f\u2060\ufeff\u00ad]")


def _decode(data: str) -> str:
    padded = data + "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(padded).decode("utf-8", errors="replace")


def html_to_text(html: str) -> str:
    text = _BLOCK.sub("\n", _DROP.sub(" ", html))
    return clean(html_module.unescape(_TAG.sub("", text)))


def clean(text: str) -> str:
    text = _INVISIBLE.sub("", text.replace("\xa0", " "))
    lines = (re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines())
    return "\n".join(line for line in lines if line)


def extract_plain_text(payload: dict) -> str:
    parts: dict[str, list[str]] = {"text/plain": [], "text/html": []}

    def walk(part: dict) -> None:
        for sub in part.get("parts") or []:
            walk(sub)
        data = part.get("body", {}).get("data")
        if data and not part.get("filename") and part.get("mimeType") in parts:
            parts[part["mimeType"]].append(_decode(data))

    walk(payload)
    html = html_to_text("\n".join(parts["text/html"]))
    return html if len(html) > 20 else clean("\n".join(parts["text/plain"]))

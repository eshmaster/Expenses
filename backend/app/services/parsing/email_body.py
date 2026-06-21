"""Extract plain text from a Gmail message payload.

Used transiently during parsing only: the caller fetches the body, we turn it
into text for the rule parser, and it is then discarded — never stored or logged
(constraint #5). Prefers text/plain; falls back to a crude HTML-to-text strip.
"""

from __future__ import annotations

import base64
import html as html_module
import re

_TAG_RE = re.compile(r"<[^>]+>")
_SCRIPT_STYLE_RE = re.compile(r"(?is)<(script|style)\b.*?</\1>")


def _decode_b64url(data: str) -> str:
    return base64.urlsafe_b64decode(data.encode("utf-8")).decode("utf-8", errors="replace")


def _strip_html(html: str) -> str:
    html = _SCRIPT_STYLE_RE.sub(" ", html)
    text = _TAG_RE.sub(" ", html)
    text = html_module.unescape(text)
    return re.sub(r"[ \t]+", " ", text)


def extract_plain_text(payload: dict) -> str:
    """Walk the MIME tree and return the best-effort plain-text body."""
    plains: list[str] = []
    htmls: list[str] = []

    def walk(part: dict) -> None:
        mime = part.get("mimeType", "")
        body = part.get("body", {})
        data = body.get("data")
        subparts = part.get("parts")
        if subparts:
            for sub in subparts:
                walk(sub)
        elif data:
            if mime == "text/plain":
                plains.append(_decode_b64url(data))
            elif mime == "text/html":
                htmls.append(_decode_b64url(data))

    walk(payload)
    if plains:
        return "\n".join(plains)
    if htmls:
        return _strip_html("\n".join(htmls))
    return ""

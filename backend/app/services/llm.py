"""LLM fallback extraction.

Sends PII-redacted email text to the configured provider and parses a STRICT
JSON transaction back. We validate the JSON against schemas.LLMResult before it
is ever used — LLM output is never trusted blind, never eval'd.

Provider is selected via LLM_PROVIDER; SDKs are imported lazily so the unused
provider isn't a hard dependency.
"""

from __future__ import annotations

import json
import logging

from app.config import get_settings
from app.schemas import LLMResult
from app.services.categorize import DEFAULT_CATEGORIES

logger = logging.getLogger("expenses.llm")

_SYSTEM_PROMPT = (
    "You extract a SINGLE financial transaction from the text of an email "
    "(a receipt, order confirmation, or payment notification). The text has "
    "already been PII-redacted; tokens like [NAME], [EMAIL], [CARD ****1234] "
    "and [NUMBER] are placeholders — do not try to recover them.\n\n"
    "Return ONLY a JSON object (no prose) with exactly these keys:\n"
    "- is_transaction (boolean): true ONLY if this email represents an actual "
    "completed purchase, payment, or refund by the recipient. Advertisements that "
    "mention a price, discounts, vouchers, quotes, free trials, declined payments, "
    "account statements, e-wallet top-ups, shipping-only updates and OTPs are NOT "
    "transactions.\n"
    "- merchant (string|null): the shop or service that was paid, not the bank or payment processor.\n"
    "- amount (number|null): the grand total actually paid (not subtotals/fees).\n"
    "- currency (string): 3-letter ISO code (e.g. MYR, USD, IDR). Default MYR.\n"
    '- direction (string): "debit" if money out, "credit" if money in (refund).\n'
    "- date (string|null): ISO date YYYY-MM-DD of the transaction.\n"
    "- category (string|null): one of: {categories}.\n"
    "- confidence (number): 0..1, your confidence in this extraction.\n"
    "If it is not a transaction, set is_transaction=false and the rest null."
)


def _is_real_key(key: str) -> bool:
    # Treat empty or the .env.example placeholders as "not configured".
    return bool(key) and not key.startswith("replace-with")


def is_configured() -> bool:
    s = get_settings()
    if s.llm_provider == "openai":
        return _is_real_key(s.openai_api_key)
    if s.llm_provider == "anthropic":
        return _is_real_key(s.anthropic_api_key)
    return False


def _system_prompt() -> str:
    return _SYSTEM_PROMPT.format(categories=", ".join(DEFAULT_CATEGORIES))


def _call_openai(user_text: str) -> str:
    from openai import OpenAI  # lazy import

    s = get_settings()
    client = OpenAI(api_key=s.openai_api_key)
    resp = client.chat.completions.create(
        model=s.openai_model,
        temperature=0,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": _system_prompt()},
            {"role": "user", "content": user_text},
        ],
    )
    return resp.choices[0].message.content or "{}"


def _call_anthropic(user_text: str) -> str:
    from anthropic import Anthropic  # lazy import

    s = get_settings()
    client = Anthropic(api_key=s.anthropic_api_key)
    msg = client.messages.create(
        model=s.anthropic_model,
        max_tokens=512,
        temperature=0,
        system=_system_prompt() + "\nReturn only the JSON object.",
        messages=[{"role": "user", "content": user_text}],
    )
    return "".join(block.text for block in msg.content if block.type == "text")


def extract(redacted_text: str) -> tuple[bool, LLMResult | None]:
    """Run the LLM extraction.

    Returns (call_ok, result):
      - (False, None): the API call itself failed (network/quota) — retryable.
      - (True, None):  the call worked but the response was unusable — terminal.
      - (True, LLMResult): success.

    `redacted_text` (subject included) MUST already be PII-redacted by the caller.
    """
    s = get_settings()

    try:
        if s.llm_provider == "openai":
            raw = _call_openai(redacted_text)
        elif s.llm_provider == "anthropic":
            raw = _call_anthropic(redacted_text)
        else:
            raise RuntimeError(f"Unknown LLM_PROVIDER: {s.llm_provider}")
    except Exception:
        logger.exception("LLM call failed")
        return False, None

    try:
        data = json.loads(raw)
        return True, LLMResult.model_validate(data)
    except Exception:
        # Call succeeded but the body is malformed/invalid — never trust it.
        logger.warning("LLM returned invalid JSON / shape; rejected")
        return True, None

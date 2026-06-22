"""Pydantic request/response schemas. Every write endpoint validates input here
before it touches the DB (security spine: input validation on every endpoint)."""

from __future__ import annotations

from datetime import date as date_type
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class TransactionCreate(BaseModel):
    merchant: str = Field(min_length=1, max_length=256)
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    currency: str = Field(default="MYR", min_length=3, max_length=3)
    direction: Literal["debit", "credit"] = "debit"
    date: datetime | None = None
    category: str | None = Field(default=None, max_length=64)

    @field_validator("currency")
    @classmethod
    def _upper_currency(cls, v: str) -> str:
        return v.upper()


class TransactionUpdate(BaseModel):
    merchant: str | None = Field(default=None, min_length=1, max_length=256)
    amount: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=2)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    direction: Literal["debit", "credit"] | None = None
    date: datetime | None = None
    category: str | None = Field(default=None, max_length=64)
    reviewed: bool | None = None
    # Set false to clear a suspected-duplicate flag (keep both transactions).
    is_duplicate: bool | None = None

    @field_validator("currency")
    @classmethod
    def _upper_currency(cls, v: str | None) -> str | None:
        return v.upper() if v else v


class LLMResult(BaseModel):
    """Strict shape we require back from the LLM. Anything outside this is
    rejected (never trust LLM output without schema validation)."""

    is_transaction: bool = False
    merchant: str | None = None
    amount: Decimal | None = Field(default=None, ge=0)
    currency: str = "MYR"
    direction: Literal["debit", "credit"] = "debit"
    date: date_type | None = None
    category: str | None = None
    confidence: float = 0.5

    @field_validator("currency")
    @classmethod
    def _ccy(cls, v: str) -> str:
        v = (v or "MYR").upper()
        return v if len(v) == 3 and v.isalpha() else "MYR"

    @field_validator("confidence")
    @classmethod
    def _clamp(cls, v: float) -> float:
        return max(0.0, min(1.0, float(v)))

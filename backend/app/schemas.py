"""Pydantic request/response schemas. Every write endpoint validates input here
before it touches the DB (security spine: input validation on every endpoint)."""

from __future__ import annotations

import re
from datetime import date as date_type
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import Query
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator

from app.services.categorize import DEFAULT_CATEGORIES
from app.services.parsing.money import parse_number


Month = Annotated[str | None, Query(pattern=r"^20\d\d-(0[1-9]|1[0-2])$")]


def _known_category(v: str | None) -> str | None:
    if v is not None and v not in DEFAULT_CATEGORIES:
        raise ValueError("Unknown category")
    return v


Category = Annotated[str | None, AfterValidator(_known_category)]


class TransactionCreate(BaseModel):
    merchant: str = Field(min_length=1, max_length=256)
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    currency: str = Field(default="MYR", pattern=r"^[A-Za-z]{3}$")
    direction: Literal["debit", "credit"] = "debit"
    date: datetime | None = None
    category: Category = None

    @field_validator("currency")
    @classmethod
    def _upper_currency(cls, v: str) -> str:
        return v.upper()


class TransactionUpdate(BaseModel):
    merchant: str | None = Field(default=None, min_length=1, max_length=256)
    amount: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=2)
    currency: str | None = Field(default=None, pattern=r"^[A-Za-z]{3}$")
    direction: Literal["debit", "credit"] | None = None
    date: datetime | None = None
    category: Category = None
    reviewed: bool | None = None
    # Set false to clear a suspected-duplicate flag (keep both transactions).
    is_duplicate: bool | None = None

    @field_validator("currency")
    @classmethod
    def _upper_currency(cls, v: str | None) -> str | None:
        return v.upper() if v else v


class DataDeleteRequest(BaseModel):
    # Must equal "DELETE" to proceed — guards against accidental wipes.
    confirm: str


class BudgetUpsert(BaseModel):
    # null/0 deletes the budget for the category.
    limit: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)


class LLMResult(BaseModel):
    """Validated shape we require back from the LLM. We never trust LLM output
    blind — but we coerce common formatting variations (amount with symbols,
    non-ISO or empty dates, stringified booleans) to None/defaults rather than
    rejecting the whole extraction, so a stray field doesn't lose a real txn."""

    model_config = ConfigDict(extra="ignore")

    is_transaction: bool = False
    merchant: str | None = None
    amount: Decimal | None = Field(default=None, ge=0)
    currency: str = "MYR"
    direction: Literal["debit", "credit"] = "debit"
    date: date_type | None = None
    category: str | None = None
    confidence: float = 0.5

    @field_validator("is_transaction", mode="before")
    @classmethod
    def _bool(cls, v) -> bool:
        if isinstance(v, bool):
            return v
        if isinstance(v, str):
            return v.strip().lower() in ("true", "yes", "1")
        return bool(v)

    @field_validator("amount", mode="before")
    @classmethod
    def _amount(cls, v):
        if v is None or v == "":
            return None
        if isinstance(v, (int, float, Decimal)):
            return v
        return parse_number(re.sub(r"[^\d.,]", "", str(v)))

    @field_validator("date", mode="before")
    @classmethod
    def _date(cls, v):
        if not v or not isinstance(v, str):
            return v or None
        v = v.strip()
        try:
            return date_type.fromisoformat(v[:10])
        except ValueError:
            for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%d %b %Y", "%d %B %Y", "%m/%d/%Y"):
                try:
                    return datetime.strptime(v, fmt).date()
                except ValueError:
                    continue
            return None

    @field_validator("direction", mode="before")
    @classmethod
    def _dir(cls, v) -> str:
        v = str(v).strip().lower()
        return v if v in ("debit", "credit") else "debit"

    @field_validator("currency", mode="before")
    @classmethod
    def _ccy(cls, v) -> str:
        v = str(v or "MYR").upper().strip()
        return v if len(v) == 3 and v.isalpha() else "MYR"

    @field_validator("confidence", mode="before")
    @classmethod
    def _conf(cls, v) -> float:
        try:
            return max(0.0, min(1.0, float(v)))
        except (TypeError, ValueError):
            return 0.5

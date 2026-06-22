"""Category vocabulary for the UI dropdowns."""

from __future__ import annotations

from fastapi import APIRouter

from app.services.categorize import DEFAULT_CATEGORIES

router = APIRouter(prefix="/api/categories", tags=["categories"])


@router.get("")
def list_categories() -> list[str]:
    return DEFAULT_CATEGORIES

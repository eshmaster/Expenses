"""Phase 6 endpoints: anomalies, budgets, recurring subscriptions."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas import BudgetUpsert, Month
from app.services import budgets as budget_service
from app.services.anomalies import detect_anomalies
from app.services.categorize import DEFAULT_CATEGORIES
from app.services.recurring import detect_recurring

router = APIRouter(prefix="/api", tags=["insights"])


@router.get("/anomalies")
def anomalies(db: Session = Depends(get_db)):
    return detect_anomalies(db)


@router.get("/recurring")
def recurring(db: Session = Depends(get_db)):
    return detect_recurring(db)


@router.get("/budgets")
def list_budgets(month: Month = None, db: Session = Depends(get_db)):
    return budget_service.list_budgets(db, month)


@router.put("/budgets/{category}")
def set_budget(category: str, payload: BudgetUpsert, db: Session = Depends(get_db)):
    if category not in DEFAULT_CATEGORIES:
        raise HTTPException(status_code=400, detail="Unknown category")
    budget_service.set_budget(db, category, payload.limit)
    return {"category": category, "limit": str(payload.limit) if payload.limit else None}

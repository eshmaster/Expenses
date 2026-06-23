"""Audit trail helpers."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog


def record(
    db: Session,
    action: str,
    *,
    method: str | None = None,
    path: str | None = None,
    status_code: int | None = None,
    detail: str | None = None,
) -> None:
    db.add(
        AuditLog(
            action=action,
            method=method,
            path=path,
            status_code=status_code,
            detail=detail,
        )
    )
    db.commit()


def recent(db: Session, limit: int = 200) -> list[AuditLog]:
    return list(
        db.execute(select(AuditLog).order_by(AuditLog.ts.desc()).limit(limit))
        .scalars()
        .all()
    )

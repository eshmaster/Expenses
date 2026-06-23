"""Expenses — FastAPI application entrypoint."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api import (
    auth,
    categories,
    dashboard,
    data,
    export,
    gmail,
    health,
    insights,
    transactions,
)
from app.config import get_settings
from app.db import Base, SessionLocal, engine, verify_encryption
from app.migrations import run_lightweight_migrations
from app.models import AuditLog

logger = logging.getLogger("expenses.audit")

# Paths that change/expose financial data — audited at the HTTP layer. We log
# mutations (write actions) and explicit data exports; high-frequency read
# polling (transaction/dashboard GETs) is intentionally NOT logged to keep the
# trail meaningful rather than noisy.
_AUDIT_SKIP_PATHS = {"/api/health", "/api/audit", "/api/auth/status"}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # On startup, prove the database opens AND is genuinely SQLCipher-encrypted.
    # Fail fast here rather than discovering an unencrypted DB later.
    version = verify_encryption()
    print(f"[Expenses] SQLCipher OK (cipher_version={version})")
    # Import models so their tables are registered on Base before create_all.
    from app import models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    # Apply additive column migrations to pre-existing tables.
    run_lightweight_migrations()
    yield


settings = get_settings()

app = FastAPI(
    title="Expenses API",
    description="Single-user, self-hosted Gmail-connected expense tracker.",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def audit_middleware(request: Request, call_next):
    response = await call_next(request)
    try:
        path = request.url.path
        method = request.method
        should_log = (
            path.startswith("/api")
            and path not in _AUDIT_SKIP_PATHS
            and (method in ("POST", "PUT", "PATCH", "DELETE") or path.startswith("/api/export"))
        )
        if should_log:
            db = SessionLocal()
            try:
                db.add(
                    AuditLog(
                        action=f"{method} {path}",
                        method=method,
                        path=path,
                        status_code=response.status_code,
                    )
                )
                db.commit()
            finally:
                db.close()
    except Exception:
        # Auditing must never break the actual request.
        logger.exception("audit middleware failed")
    return response


app.include_router(health.router)
app.include_router(auth.router)
app.include_router(gmail.router)
app.include_router(transactions.router)
app.include_router(categories.router)
app.include_router(dashboard.router)
app.include_router(insights.router)
app.include_router(data.router)
app.include_router(export.router)


@app.get("/")
def root() -> dict:
    return {"app": "Expenses", "docs": "/docs", "health": "/api/health"}

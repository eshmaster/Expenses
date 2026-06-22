"""Expenses — FastAPI application entrypoint."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import (
    auth,
    categories,
    dashboard,
    gmail,
    health,
    insights,
    transactions,
)
from app.config import get_settings
from app.db import Base, engine, verify_encryption
from app.migrations import run_lightweight_migrations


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

app.include_router(health.router)
app.include_router(auth.router)
app.include_router(gmail.router)
app.include_router(transactions.router)
app.include_router(categories.router)
app.include_router(dashboard.router)
app.include_router(insights.router)


@app.get("/")
def root() -> dict:
    return {"app": "Expenses", "docs": "/docs", "health": "/api/health"}

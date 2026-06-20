"""Health endpoint — proves the API is up and the encrypted DB is reachable."""

from fastapi import APIRouter

from app.db import verify_encryption

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health")
def health() -> dict:
    """Liveness + encrypted-DB readiness check.

    Reports the SQLCipher cipher version so it's visible that the database is
    genuinely encrypted, not plain SQLite.
    """
    try:
        cipher_version = verify_encryption()
        db_ok = True
    except Exception as exc:  # surface, don't crash the endpoint
        cipher_version = None
        db_ok = False
        detail = str(exc)
        return {
            "status": "degraded",
            "app": "Expenses",
            "database": {"ok": db_ok, "encrypted": False, "error": detail},
        }

    return {
        "status": "ok",
        "app": "Expenses",
        "database": {
            "ok": db_ok,
            "encrypted": True,
            "cipher_version": cipher_version,
        },
    }

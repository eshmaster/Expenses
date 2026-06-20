"""Google OAuth endpoints (Gmail, read-only)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.services import gmail as gmail_service
from app.services import google_oauth

router = APIRouter(prefix="/api/auth", tags=["auth"])

# CSRF protection for the OAuth round-trip. Single-user, local app: an in-memory
# set of pending `state` values is sufficient (it's wiped on restart, which only
# means an in-flight login must be restarted). Each state is single-use.
_pending_states: set[str] = set()


@router.get("/google/login")
def google_login():
    settings = get_settings()
    if not settings.google_client_id or not settings.google_client_secret:
        raise HTTPException(
            status_code=503,
            detail="Google OAuth is not configured. Set GOOGLE_CLIENT_ID and "
            "GOOGLE_CLIENT_SECRET in your .env.",
        )
    flow = google_oauth.build_flow()
    auth_url, state = flow.authorization_url(
        access_type="offline",  # request a refresh token for unattended sync
        include_granted_scopes="true",
        prompt="consent",  # force consent so a refresh_token is returned
    )
    _pending_states.add(state)
    return RedirectResponse(auth_url)


@router.get("/google/callback")
def google_callback(
    request: Request,
    db: Session = Depends(get_db),
    state: str | None = None,
    code: str | None = None,
    error: str | None = None,
):
    settings = get_settings()
    if error:
        return RedirectResponse(f"{settings.frontend_url}/?gmail_error={error}")
    if not state or state not in _pending_states:
        raise HTTPException(status_code=400, detail="Invalid or expired OAuth state.")
    _pending_states.discard(state)

    flow = google_oauth.build_flow(state=state)
    # Exchange the authorization code for tokens using the full callback URL.
    flow.fetch_token(authorization_response=str(request.url))
    gmail_service.store_credentials_from_flow(db, flow)
    return RedirectResponse(f"{settings.frontend_url}/?gmail_connected=1")


@router.get("/status")
def auth_status(db: Session = Depends(get_db)):
    account = gmail_service.get_connected_account(db)
    if account is None:
        return {"connected": False}
    return {
        "connected": True,
        "email": account.email_address,
        "scopes": account.scopes,
    }


@router.post("/disconnect")
def disconnect(db: Session = Depends(get_db)):
    removed = gmail_service.disconnect(db)
    return {"disconnected": removed}

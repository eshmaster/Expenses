"""Google OAuth flow construction.

SECURITY: we request the READ-ONLY Gmail scope and nothing else. The app's
entire job is to read and analyze email — it must never be able to send, modify,
or delete messages. Requesting a broader scope would violate that guarantee and
expand the blast radius if the token ever leaked. So this list stays a single,
read-only scope, by design.
"""

from __future__ import annotations

import os

from google_auth_oauthlib.flow import Flow

from app.config import get_settings

GMAIL_SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]

# Local, self-hosted, single-user development runs over http://localhost rather
# than https. oauthlib refuses non-https redirect URIs unless we opt in. This is
# acceptable ONLY because all traffic stays on the local loopback interface;
# never enable this in a public deployment.
os.environ.setdefault("OAUTHLIB_INSECURE_TRANSPORT", "1")


def _client_config() -> dict:
    s = get_settings()
    return {
        "web": {
            "client_id": s.google_client_id,
            "client_secret": s.google_client_secret,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": [s.google_oauth_redirect_uri],
        }
    }


def build_flow(state: str | None = None) -> Flow:
    s = get_settings()
    return Flow.from_client_config(
        _client_config(),
        scopes=GMAIL_SCOPES,
        redirect_uri=s.google_oauth_redirect_uri,
        state=state,
    )

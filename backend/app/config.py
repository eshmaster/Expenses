"""Application configuration, loaded entirely from the environment.

Hard constraint: no hardcoded secrets. Every secret (DB key, OAuth client
secret, LLM API keys) is read from the environment / `.env` — never committed.
"""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",  # ignore env vars we don't model yet (added in later phases)
    )

    # --- App ---
    app_env: str = "development"
    backend_host: str = "127.0.0.1"
    backend_port: int = 8000
    # Comma-separated list of allowed CORS origins (the Vite dev server).
    cors_origins: str = "http://localhost:5173"

    # --- Database (SQLCipher) ---
    database_path: str = "./data/expenses.db"
    # Passphrase that encrypts the ENTIRE database file at rest. No default in
    # production: an empty key means an unencrypted DB, which violates the
    # encryption-at-rest constraint, so db.py refuses to start without it.
    db_encryption_key: str = Field(default="")

    # --- Token / field encryption (used from Phase 2 onward) ---
    token_encryption_key: str = Field(default="")

    # --- Google OAuth (Gmail, read-only) ---
    google_client_id: str = ""
    google_client_secret: str = ""
    google_oauth_redirect_uri: str = "http://localhost:8000/api/auth/google/callback"
    # Where the callback sends the browser back to after connecting (the SPA).
    frontend_url: str = "http://localhost:5173"
    # Gmail search query applied on every sync. Time-bounded by default so we
    # don't trawl the whole mailbox, but NOT a sender allowlist (that would
    # silently miss transactions and starve the Phase 5 LLM of unknown receipts).
    gmail_fetch_query: str = "newer_than:6m"
    # Upper bound on messages pulled per sync (across paginated pages).
    gmail_fetch_max: int = 250

    # --- LLM fallback parser (Phase 5) ---
    llm_provider: str = "openai"  # "openai" | "anthropic"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-haiku-4-5-20251001"
    # Transactions below this confidence go to the review queue.
    llm_review_threshold: float = 0.7

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()

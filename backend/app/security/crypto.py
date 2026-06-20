"""Symmetric encryption for secrets stored in the DB (e.g. OAuth tokens).

The OAuth token is itself a credential: if the database file is ever read, the
token must not be usable. So we encrypt it with Fernet (AES-128-CBC + HMAC)
using TOKEN_ENCRYPTION_KEY from the environment — this is a second layer on top
of the whole-DB SQLCipher encryption (defense in depth).
"""

from __future__ import annotations

from cryptography.fernet import Fernet

from app.config import get_settings


def _fernet() -> Fernet:
    key = get_settings().token_encryption_key
    if not key:
        # Fail loud rather than store an OAuth token in plaintext.
        raise RuntimeError(
            "TOKEN_ENCRYPTION_KEY is not set. Refusing to store OAuth tokens "
            "unencrypted. Generate a key (see .env.example) and set it in .env."
        )
    return Fernet(key.encode() if isinstance(key, str) else key)


def encrypt(plaintext: str) -> bytes:
    return _fernet().encrypt(plaintext.encode("utf-8"))


def decrypt(token: bytes) -> str:
    return _fernet().decrypt(token).decode("utf-8")

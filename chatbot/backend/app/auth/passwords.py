"""Bcrypt password verification and hashing (no plaintext fallback)."""

from __future__ import annotations

import bcrypt

BCRYPT_PREFIXES = ("$2a$", "$2b$", "$2y$")


def is_bcrypt_hash(stored_password: str | None) -> bool:
    """Return True only if stored_password is a valid bcrypt hash string."""
    if not stored_password:
        return False
    return stored_password.startswith(BCRYPT_PREFIXES) and len(stored_password) >= 59


def hash_password(plain_password: str, rounds: int = 12) -> str:
    """Hash a plaintext password using bcrypt."""
    cleaned = plain_password.strip()
    if not cleaned:
        raise ValueError("Password cannot be empty")
    return bcrypt.hashpw(cleaned.encode("utf-8"), bcrypt.gensalt(rounds=rounds)).decode("utf-8")


def verify_password(plain_password: str, stored_hash: str | None) -> bool:
    """Verify password against bcrypt hash using constant-time check.

    Plaintext legacy passwords are explicitly rejected in production chatbot auth.
    """
    if not plain_password or not is_bcrypt_hash(stored_hash):
        return False
    assert stored_hash is not None
    try:
        return bcrypt.checkpw(
            plain_password.strip().encode("utf-8"),
            stored_hash.encode("utf-8"),
        )
    except ValueError:
        return False

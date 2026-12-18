"""JWT signing, verification, and opaque refresh token helpers."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from jwt import InvalidTokenError

from app.auth.models import CallerContext, normalize_role
from app.config import Settings


class TokenVerificationError(Exception):
    """Raised when a JWT fails signature, expiry, issuer, audience, or claim checks."""


def generate_refresh_token() -> tuple[str, str]:
    """Return (raw_token, sha256_hex_hash)."""
    raw = secrets.token_urlsafe(48)
    digest = hash_token(raw)
    return raw, digest


def hash_token(raw_token: str) -> str:
    """Return deterministic SHA-256 hex digest of an opaque token."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_csrf_token() -> str:
    """Return a random CSRF double-submit token."""
    return secrets.token_urlsafe(32)


def create_access_token(caller: CallerContext, settings: Settings) -> tuple[str, int]:
    """Create a signed JWT carrying sub, email, role, exp, iss, aud, and role ids."""
    now = datetime.now(UTC)
    exp = now + timedelta(seconds=settings.access_token_ttl_seconds)
    payload: dict[str, Any] = {
        "sub": str(caller.user_id),
        "email": caller.email,
        "name": caller.name,
        "role": caller.role.value,
        "available_roles": [r.value for r in caller.available_roles],
        "coach_id": caller.coach_id,
        "trainer_id": caller.trainer_id,
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
        "jti": str(uuid.uuid4()),
        "token_type": "access",
    }
    token = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return token, settings.access_token_ttl_seconds


def decode_access_token(token: str, settings: Settings) -> CallerContext:
    """Strictly verify JWT signature, expiry, issuer, audience, and required claims."""
    verify_key = settings.jwt_public_key if settings.jwt_algorithm == "RS256" else settings.jwt_secret_key
    try:
        payload = jwt.decode(
            token,
            verify_key,
            algorithms=[settings.jwt_algorithm],
            issuer=settings.jwt_issuer,
            audience=settings.jwt_audience,
            options={"require": ["sub", "email", "role", "exp", "iss", "aud", "iat"]},
        )
    except InvalidTokenError as exc:
        raise TokenVerificationError("Invalid or expired session token") from exc

    if payload.get("token_type") != "access":
        raise TokenVerificationError("Invalid token type")

    try:
        user_id = int(payload["sub"])
        role = normalize_role(str(payload["role"]))
        available_raw = payload.get("available_roles") or [role.value]
        available_roles = tuple(normalize_role(str(r)) for r in available_raw)
        coach_id_raw = payload.get("coach_id")
        trainer_id_raw = payload.get("trainer_id")
        return CallerContext(
            user_id=user_id,
            email=str(payload["email"]),
            name=str(payload.get("name") or payload["email"]),
            role=role,
            available_roles=available_roles,
            coach_id=int(coach_id_raw) if coach_id_raw is not None else None,
            trainer_id=int(trainer_id_raw) if trainer_id_raw is not None else None,
        )
    except (KeyError, ValueError, TypeError) as exc:
        raise TokenVerificationError("Malformed token claims") from exc

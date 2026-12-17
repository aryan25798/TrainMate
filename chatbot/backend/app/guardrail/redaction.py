"""PII and secret redaction for logs and audit records."""

from __future__ import annotations

import re
from typing import Any

_SENSITIVE_KEYS = frozenset(
    {
        "password",
        "secret",
        "token",
        "access_token",
        "refresh_token",
        "api_key",
        "authorization",
        "cookie",
        "csrf",
        "jwt",
    }
)
_EMAIL_RE = re.compile(r"([A-Za-z0-9._%+-]{1,2})[A-Za-z0-9._%+-]*(@[A-Za-z0-9.-]+\.[A-Za-z]{2,})")
_BEARER_RE = re.compile(r"Bearer\s+[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE)


def mask_email(value: str) -> str:
    """Mask email local-part while keeping domain identifiable for support."""
    return _EMAIL_RE.sub(r"\1***\2", value)


def redact_string(value: str, max_len: int = 400) -> str:
    """Redact bearer tokens and emails in log strings."""
    cleaned = _BEARER_RE.sub("Bearer [REDACTED]", value)
    cleaned = mask_email(cleaned)
    if len(cleaned) > max_len:
        return cleaned[:max_len] + "...[truncated]"
    return cleaned


def redact_dict(data: dict[str, Any]) -> dict[str, Any]:
    """Recursively redact sensitive fields and PII before persisting audit/log payloads."""
    sanitized: dict[str, Any] = {}
    for key, val in data.items():
        lower_key = key.lower()
        if any(s in lower_key for s in _SENSITIVE_KEYS):
            sanitized[key] = "[REDACTED]"
        elif isinstance(val, dict):
            sanitized[key] = redact_dict(val)
        elif isinstance(val, list):
            sanitized[key] = [
                redact_dict(item)
                if isinstance(item, dict)
                else (redact_string(item) if isinstance(item, str) else item)
                for item in val
            ]
        elif isinstance(val, str):
            sanitized[key] = redact_string(val)
        else:
            sanitized[key] = val
    return sanitized

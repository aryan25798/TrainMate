"""Structured JSON logging with automatic PII/secret redaction."""

from __future__ import annotations

import json
import logging
import sys
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

from app.guardrail.redaction import redact_dict, redact_string

ctx_request_id: ContextVar[str | None] = ContextVar("request_id", default=None)
ctx_thread_id: ContextVar[str | None] = ContextVar("thread_id", default=None)
ctx_user_id: ContextVar[int | None] = ContextVar("user_id", default=None)
ctx_role: ContextVar[str | None] = ContextVar("role", default=None)


class JsonLogFormatter(logging.Formatter):
    """Render log records as single-line JSON with request context and redaction."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_string(record.getMessage(), max_len=1000),
            "request_id": getattr(record, "request_id", None) or ctx_request_id.get(),
            "thread_id": getattr(record, "thread_id", None) or ctx_thread_id.get(),
            "user_id": getattr(record, "user_id", None) or ctx_user_id.get(),
            "role": getattr(record, "role", None) or ctx_role.get(),
        }
        for field in ("agent", "tool", "latency_ms", "provider", "status"):
            val = getattr(record, field, None)
            if val is not None:
                payload[field] = val

        extra_data = getattr(record, "extra_data", None)
        if isinstance(extra_data, dict):
            payload["data"] = redact_dict(extra_data)

        if record.exc_info and record.exc_info[0] is not None:
            payload["error_type"] = record.exc_info[0].__name__

        return json.dumps({k: v for k, v in payload.items() if v is not None}, default=str)


def configure_logging(level: str = "INFO") -> None:
    """Configure root logger for structured JSON output."""
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonLogFormatter())
    root.handlers = [handler]
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("psycopg.pool").setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)

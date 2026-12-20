"""Idempotency key repository."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import Any

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb


def compute_request_hash(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


async def acquire_idempotency_key(
    conn: AsyncConnection[Any],
    *,
    user_id: int,
    endpoint: str,
    key: str,
    request_hash: str,
    ttl_seconds: int = 86400,
    stale_after_seconds: int = 90,
) -> tuple[str, dict[str, Any] | None]:
    """Attempt to acquire an idempotency record.

    Returns (state, record):
      - ('NEW', None) -> caller owns execution
      - ('REPLAY', record) -> caller should return stored response
      - ('CONFLICT', record) -> same key used with different request body
      - ('IN_PROGRESS', record) -> concurrent execution in flight
    """
    expires_at = datetime.now(UTC) + timedelta(seconds=ttl_seconds)
    async with conn.cursor() as cur:
        # Remove expired record for same key so key reuse after TTL is clean
        await cur.execute(
            """
            DELETE FROM chatbot.idempotency_key
            WHERE user_id = %s AND endpoint = %s AND key = %s AND expires_at <= NOW()
            """,
            (user_id, endpoint, key),
        )
        await cur.execute(
            """
            INSERT INTO chatbot.idempotency_key (user_id, endpoint, key, request_hash, status, expires_at)
            VALUES (%s, %s, %s, %s, 'IN_PROGRESS', %s)
            ON CONFLICT (user_id, endpoint, key) DO NOTHING
            RETURNING id
            """,
            (user_id, endpoint, key, request_hash, expires_at),
        )
        inserted = await cur.fetchone()
        if inserted is not None:
            return "NEW", None

        await cur.execute(
            """
            SELECT * FROM chatbot.idempotency_key
            WHERE user_id = %s AND endpoint = %s AND key = %s
            FOR UPDATE
            """,
            (user_id, endpoint, key),
        )
        existing = await cur.fetchone()
        assert existing is not None
        if existing["request_hash"] != request_hash:
            return "CONFLICT", existing
        if existing["status"] == "COMPLETED":
            return "REPLAY", existing
        if existing["status"] == "FAILED":
            # Allow re-attempt on previously failed request with identical payload
            await cur.execute(
                """
                UPDATE chatbot.idempotency_key
                SET status = 'IN_PROGRESS', created_at = NOW(), expires_at = %s
                WHERE id = %s
                """,
                (expires_at, existing["id"]),
            )
            return "NEW", None
        created_at = existing.get("created_at")
        if isinstance(created_at, datetime):
            age_seconds = (datetime.now(UTC) - created_at.astimezone(UTC)).total_seconds()
            if age_seconds >= stale_after_seconds:
                # Reclaim orphaned IN_PROGRESS rows left behind by a crashed/restarted worker
                await cur.execute(
                    """
                    UPDATE chatbot.idempotency_key
                    SET status = 'IN_PROGRESS', created_at = NOW(), expires_at = %s
                    WHERE id = %s
                    """,
                    (expires_at, existing["id"]),
                )
                return "NEW", None
        return "IN_PROGRESS", existing


async def get_idempotency_record(
    conn: AsyncConnection[Any],
    *,
    user_id: int,
    endpoint: str,
    key: str,
) -> dict[str, Any] | None:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT status, request_hash, response_status, stored_response, created_at
            FROM chatbot.idempotency_key
            WHERE user_id = %s AND endpoint = %s AND key = %s
            """,
            (user_id, endpoint, key),
        )
        row = await cur.fetchone()
        return dict(row) if row is not None else None


async def complete_idempotency_key(
    conn: AsyncConnection[Any],
    *,
    user_id: int,
    endpoint: str,
    key: str,
    status_code: int,
    stored_response: dict[str, Any],
    failed: bool = False,
) -> None:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            UPDATE chatbot.idempotency_key
            SET status = %s,
                response_status = %s,
                stored_response = %s
            WHERE user_id = %s AND endpoint = %s AND key = %s
            """,
            (
                "FAILED" if failed else "COMPLETED",
                status_code,
                Jsonb(stored_response),
                user_id,
                endpoint,
                key,
            ),
        )

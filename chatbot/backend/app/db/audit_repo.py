"""Append-only audit log, HITL request, idempotency, conversation, email, and reconciliation repos."""

from __future__ import annotations

from typing import Any

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb

from app.guardrail.redaction import redact_dict


async def append_audit_log(
    conn: AsyncConnection[Any],
    *,
    actor_user_id: int,
    actor_role: str,
    action_type: str,
    tool_name: str,
    args: dict[str, Any],
    result_status: str,
    result_summary: dict[str, Any],
    thread_id: str | None = None,
    idempotency_key: str | None = None,
    request_id: str | None = None,
) -> int:
    redacted_args = redact_dict(args)
    redacted_summary = redact_dict(result_summary)
    async with conn.cursor() as cur:
        await cur.execute(
            """
            INSERT INTO chatbot.agent_audit_log (
                actor_user_id, actor_role, action_type, tool_name,
                redacted_args, result_status, result_summary,
                thread_id, idempotency_key, request_id
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING audit_id
            """,
            (
                actor_user_id,
                actor_role,
                action_type,
                tool_name,
                Jsonb(redacted_args),
                result_status,
                Jsonb(redacted_summary),
                thread_id,
                idempotency_key,
                request_id,
            ),
        )
        row = await cur.fetchone()
        assert row is not None
        return int(row["audit_id"])

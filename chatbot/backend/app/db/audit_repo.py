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
    actor_email: str | None = None,
) -> int:
    redacted_args = redact_dict(args)
    redacted_summary = redact_dict(result_summary)
    async with conn.cursor() as cur:
        await cur.execute(
            """
            INSERT INTO chatbot.agent_audit_log (
                actor_user_id, actor_role, actor_email, action_type, tool_name,
                redacted_args, result_status, result_summary,
                thread_id, idempotency_key, request_id
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING audit_id
            """,
            (
                actor_user_id,
                actor_role,
                actor_email,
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


async def list_audit_logs(
    conn: AsyncConnection[Any],
    *,
    actor_user_id: int | None = None,
    tool_name: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    limit: int = 30,
    before_id: int | None = None,
) -> tuple[list[dict[str, Any]], int | None, bool]:
    """Read-only paginated audit log query for Admin Console."""
    from psycopg import sql

    clauses: list[sql.SQL] = []
    params: list[Any] = []
    if actor_user_id is not None:
        clauses.append(sql.SQL("a.actor_user_id = %s"))
        params.append(actor_user_id)
    if tool_name and tool_name.strip():
        clauses.append(sql.SQL("a.tool_name ILIKE %s"))
        params.append(f"%{tool_name.strip()}%")
    if date_from and date_from.strip():
        clauses.append(sql.SQL("a.created_at >= %s::timestamptz"))
        params.append(date_from.strip())
    if date_to and date_to.strip():
        clauses.append(sql.SQL("a.created_at <= %s::timestamptz"))
        params.append(date_to.strip())
    if before_id is not None:
        clauses.append(sql.SQL("a.audit_id < %s"))
        params.append(before_id)

    where_sql = sql.SQL("WHERE ") + sql.SQL(" AND ").join(clauses) if clauses else sql.SQL("")
    params.append(limit + 1)
    stmt = sql.SQL(
        """
        SELECT a.audit_id, a.actor_user_id, u.name AS actor_name,
               COALESCE(a.actor_email, u.email) AS actor_email,
               a.actor_role, a.action_type, a.tool_name, a.redacted_args,
               a.result_status, a.result_summary, a.thread_id, a.request_id, a.created_at
        FROM chatbot.agent_audit_log a
        LEFT JOIN public.users u ON u.user_id = a.actor_user_id
        {where_clause}
        ORDER BY a.audit_id DESC
        LIMIT %s
        """
    ).format(where_clause=where_sql)
    async with conn.cursor() as cur:
        await cur.execute(stmt, params)
        rows = [dict(r) for r in await cur.fetchall()]
    has_more = len(rows) > limit
    items = rows[:limit]
    next_id = int(items[-1]["audit_id"]) if has_more and items else None
    return items, next_id, has_more

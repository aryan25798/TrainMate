"""HITL confirmation request repository."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb


async def create_hitl_request(
    conn: AsyncConnection[Any],
    *,
    thread_id: str,
    user_id: int,
    actor_role: str,
    action_name: str,
    tool_name: str,
    tool_args: dict[str, Any],
    target_ids: list[str],
    consequence_summary: str,
    expires_at: datetime,
) -> dict[str, Any]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            INSERT INTO chatbot.hitl_request (
                thread_id, user_id, actor_role, action_name, tool_name,
                tool_args, target_ids, consequence_summary, status, expires_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'PENDING', %s)
            RETURNING *
            """,
            (
                thread_id,
                user_id,
                actor_role,
                action_name,
                tool_name,
                Jsonb(tool_args),
                Jsonb(target_ids),
                consequence_summary,
                expires_at,
            ),
        )
        row = await cur.fetchone()
        assert row is not None
        return dict(row)


async def get_hitl_for_update(conn: AsyncConnection[Any], hitl_id: str) -> dict[str, Any] | None:
    async with conn.cursor() as cur:
        await cur.execute(
            "SELECT * FROM chatbot.hitl_request WHERE hitl_id = %s::uuid FOR UPDATE",
            (hitl_id,),
        )
        return await cur.fetchone()


async def update_hitl_decision(
    conn: AsyncConnection[Any],
    hitl_id: str,
    *,
    status: str,
    decision_result: dict[str, Any],
) -> dict[str, Any]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            UPDATE chatbot.hitl_request
            SET status = %s,
                decision_result = %s,
                decided_at = COALESCE(decided_at, NOW())
            WHERE hitl_id = %s::uuid
            RETURNING *
            """,
            (status, Jsonb(decision_result), hitl_id),
        )
        row = await cur.fetchone()
        assert row is not None
        return dict(row)


async def get_pending_hitl_for_thread(
    conn: AsyncConnection[Any],
    *,
    thread_id: str,
    user_id: int,
) -> dict[str, Any] | None:
    """Return the latest unexpired PENDING HITL request for (user_id, thread_id), if any."""
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT *
            FROM chatbot.hitl_request
            WHERE thread_id = %s
              AND user_id = %s
              AND status = 'PENDING'
              AND expires_at > NOW()
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (thread_id, user_id),
        )
        row = await cur.fetchone()
        return dict(row) if row else None

"""Conversation thread/message persistence and workload reconciliation job."""

from __future__ import annotations

from typing import Any

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb


async def ensure_thread(
    conn: AsyncConnection[Any],
    *,
    thread_id: str,
    user_id: int,
    active_role: str,
    title: str | None = None,
) -> None:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            INSERT INTO chatbot.conversation_thread (thread_id, user_id, active_role, title)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (thread_id) DO UPDATE
            SET updated_at = NOW(),
                active_role = EXCLUDED.active_role
            """,
            (thread_id, user_id, active_role, title[:200] if title else None),
        )


async def get_thread(conn: AsyncConnection[Any], thread_id: str) -> dict[str, Any] | None:
    async with conn.cursor() as cur:
        await cur.execute(
            "SELECT * FROM chatbot.conversation_thread WHERE thread_id = %s",
            (thread_id,),
        )
        return await cur.fetchone()


async def list_threads(
    conn: AsyncConnection[Any],
    user_id: int,
    *,
    limit: int = 20,
    offset: int = 0,
) -> list[dict[str, Any]]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT thread_id, user_id, active_role, title, created_at, updated_at
            FROM chatbot.conversation_thread
            WHERE user_id = %s
            ORDER BY updated_at DESC
            LIMIT %s OFFSET %s
            """,
            (user_id, limit, offset),
        )
        return list(await cur.fetchall())


async def append_message(
    conn: AsyncConnection[Any],
    *,
    thread_id: str,
    user_id: int,
    role: str,
    content: str,
    tool_events: list[dict[str, Any]] | None = None,
    cards: list[dict[str, Any]] | None = None,
    hitl_id: str | None = None,
) -> dict[str, Any]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            INSERT INTO chatbot.conversation_message (
                thread_id, user_id, role, content, tool_events, cards, hitl_id
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s::uuid)
            RETURNING *
            """,
            (
                thread_id,
                user_id,
                role,
                content,
                Jsonb(tool_events or []),
                Jsonb(cards or []),
                hitl_id,
            ),
        )
        row = await cur.fetchone()
        assert row is not None
        return dict(row)


async def list_messages(
    conn: AsyncConnection[Any],
    *,
    thread_id: str,
    user_id: int,
    limit: int = 50,
    offset: int = 0,
) -> list[dict[str, Any]]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT m.*, h.status AS hitl_status, h.action_name AS hitl_action_name,
                   h.consequence_summary AS hitl_consequence_summary, h.expires_at AS hitl_expires_at,
                   h.target_ids AS hitl_target_ids, h.decided_at AS hitl_decided_at
            FROM chatbot.conversation_message m
            LEFT JOIN chatbot.hitl_request h ON h.hitl_id = m.hitl_id
            WHERE m.thread_id = %s AND m.user_id = %s
            ORDER BY m.created_at ASC, m.message_id ASC
            LIMIT %s OFFSET %s
            """,
            (thread_id, user_id, limit, offset),
        )
        return list(await cur.fetchall())

"""Conversation thread/message persistence with keyset cursor pagination."""

from __future__ import annotations

import base64
import json
from datetime import datetime
from typing import Any

from psycopg import AsyncConnection, sql
from psycopg.types.json import Jsonb


def encode_thread_cursor(updated_at: datetime, thread_id: str) -> str:
    payload = json.dumps({"u": updated_at.isoformat(), "t": thread_id}, separators=(",", ":"))
    return base64.urlsafe_b64encode(payload.encode("utf-8")).decode("ascii")


def decode_thread_cursor(cursor: str) -> tuple[datetime, str] | None:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8")
        obj = json.loads(raw)
        return datetime.fromisoformat(str(obj["u"])), str(obj["t"])
    except Exception:
        return None


def encode_id_cursor(item_id: int) -> str:
    return base64.urlsafe_b64encode(str(item_id).encode("ascii")).decode("ascii")


def decode_id_cursor(cursor: str) -> int | None:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode("ascii")).decode("ascii")
        val = int(raw)
        return val if val > 0 else None
    except Exception:
        return None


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
            ORDER BY updated_at DESC, thread_id DESC
            LIMIT %s OFFSET %s
            """,
            (user_id, limit, offset),
        )
        return list(await cur.fetchall())


async def list_threads_paginated(
    conn: AsyncConnection[Any],
    user_id: int,
    *,
    limit: int = 20,
    cursor: str | None = None,
    query: str | None = None,
) -> tuple[list[dict[str, Any]], str | None, bool]:
    """Keyset-paginated threads with optional server-side title filtering."""
    clauses: list[sql.Composable] = [sql.SQL("user_id = %s")]
    params: list[Any] = [user_id]

    if query and query.strip():
        clauses.append(sql.SQL("COALESCE(title, thread_id) ILIKE %s"))
        params.append(f"%{query.strip()}%")

    decoded = decode_thread_cursor(cursor) if cursor else None
    if decoded is not None:
        cur_updated, cur_tid = decoded
        clauses.append(sql.SQL("(updated_at, thread_id) < (%s, %s)"))
        params.extend([cur_updated, cur_tid])

    params.append(limit + 1)
    stmt = sql.SQL(
        """
        SELECT thread_id, user_id, active_role, title, created_at, updated_at
        FROM chatbot.conversation_thread
        WHERE {where_clause}
        ORDER BY updated_at DESC, thread_id DESC
        LIMIT %s
        """
    ).format(where_clause=sql.SQL(" AND ").join(clauses))

    async with conn.cursor() as cur:
        await cur.execute(stmt, params)
        rows = [dict(r) for r in await cur.fetchall()]

    has_more = len(rows) > limit
    items = rows[:limit]
    next_cursor: str | None = None
    if has_more and items:
        last = items[-1]
        next_cursor = encode_thread_cursor(last["updated_at"], str(last["thread_id"]))
    return items, next_cursor, has_more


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


async def list_messages_paginated(
    conn: AsyncConnection[Any],
    *,
    thread_id: str,
    user_id: int,
    limit: int = 40,
    before_cursor: str | None = None,
) -> tuple[list[dict[str, Any]], str | None, bool]:
    """Fetch latest messages first (DESC keyset), returning oldest-to-newest chronological slice."""
    clauses: list[sql.Composable] = [sql.SQL("m.thread_id = %s"), sql.SQL("m.user_id = %s")]
    params: list[Any] = [thread_id, user_id]

    before_id = decode_id_cursor(before_cursor) if before_cursor else None
    if before_id is not None:
        clauses.append(sql.SQL("m.message_id < %s"))
        params.append(before_id)

    params.append(limit + 1)
    stmt = sql.SQL(
        """
        SELECT m.*, h.status AS hitl_status, h.action_name AS hitl_action_name,
               h.consequence_summary AS hitl_consequence_summary, h.expires_at AS hitl_expires_at,
               h.target_ids AS hitl_target_ids, h.decided_at AS hitl_decided_at
        FROM chatbot.conversation_message m
        LEFT JOIN chatbot.hitl_request h ON h.hitl_id = m.hitl_id
        WHERE {where_clause}
        ORDER BY m.message_id DESC
        LIMIT %s
        """
    ).format(where_clause=sql.SQL(" AND ").join(clauses))

    async with conn.cursor() as cur:
        await cur.execute(stmt, params)
        rows = [dict(r) for r in await cur.fetchall()]

    has_more = len(rows) > limit
    slice_desc = rows[:limit]
    next_cursor: str | None = None
    if has_more and slice_desc:
        next_cursor = encode_id_cursor(int(slice_desc[-1]["message_id"]))
    slice_desc.reverse()
    return slice_desc, next_cursor, has_more

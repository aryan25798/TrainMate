"""Conversation thread/message persistence backed by dedicated chat_thread & chat_message tables."""

from __future__ import annotations

import base64
import json
from datetime import datetime
from typing import Any

from psycopg import AsyncConnection, sql
from psycopg.types.json import Jsonb

_MAX_STRUCTURED_BYTES = 32_768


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


def _truncate_structured(cards: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    if not cards:
        return []
    encoded = json.dumps(cards, default=str).encode("utf-8")
    if len(encoded) <= _MAX_STRUCTURED_BYTES:
        return cards
    return [
        {
            "type": "truncated_notice",
            "message": "Structured payload truncated to keep history under 100 KB.",
            "original_count": len(cards),
        }
    ]


async def ensure_thread(
    conn: AsyncConnection[Any],
    *,
    thread_id: str,
    user_id: int,
    active_role: str,
    title: str | None = None,
) -> None:
    """Concurrency-safe thread upsert (ON CONFLICT DO NOTHING, then owner-scoped update)."""
    async with conn.cursor() as cur:
        await cur.execute(
            """
            INSERT INTO chatbot.chat_thread (id, user_id, active_role, title)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (id) DO NOTHING
            """,
            (thread_id, user_id, active_role, title[:200] if title else None),
        )
        await cur.execute(
            """
            UPDATE chatbot.chat_thread
            SET updated_at = NOW(),
                active_role = %s
            WHERE id = %s AND user_id = %s
            """,
            (active_role, thread_id, user_id),
        )


async def update_thread_title(
    conn: AsyncConnection[Any],
    *,
    thread_id: str,
    user_id: int,
    title: str,
) -> None:
    cleaned = title.strip()[:200]
    if not cleaned:
        return
    async with conn.cursor() as cur:
        await cur.execute(
            """
            UPDATE chatbot.chat_thread
            SET title = %s
            WHERE id = %s AND user_id = %s
            """,
            (cleaned, thread_id, user_id),
        )


async def get_thread(conn: AsyncConnection[Any], thread_id: str) -> dict[str, Any] | None:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT id AS thread_id, user_id, active_role, title, last_message_preview,
                   message_count, version, archived, created_at, updated_at
            FROM chatbot.chat_thread
            WHERE id = %s
            """,
            (thread_id,),
        )
        return await cur.fetchone()


async def bump_thread_version(
    conn: AsyncConnection[Any],
    *,
    thread_id: str,
    user_id: int,
) -> int:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            UPDATE chatbot.chat_thread
            SET version = COALESCE(version, 1) + 1,
                updated_at = NOW()
            WHERE id = %s AND user_id = %s
            RETURNING version
            """,
            (thread_id, user_id),
        )
        row = await cur.fetchone()
        return int(row["version"]) if row and row.get("version") is not None else 1


async def list_threads(
    conn: AsyncConnection[Any],
    user_id: int,
    *,
    limit: int = 30,
    offset: int = 0,
) -> list[dict[str, Any]]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT id AS thread_id, user_id, active_role, title, last_message_preview,
                   message_count, archived, created_at, updated_at
            FROM chatbot.chat_thread
            WHERE user_id = %s
            ORDER BY updated_at DESC, id DESC
            LIMIT %s OFFSET %s
            """,
            (user_id, limit, offset),
        )
        return list(await cur.fetchall())


async def list_threads_paginated(
    conn: AsyncConnection[Any],
    user_id: int,
    *,
    limit: int = 30,
    cursor: str | None = None,
    query: str | None = None,
) -> tuple[list[dict[str, Any]], str | None, bool]:
    """Keyset-paginated threads from chat_thread only (never reads checkpoints)."""
    clauses: list[sql.Composable] = [sql.SQL("user_id = %s")]
    params: list[Any] = [user_id]

    if query and query.strip():
        clauses.append(sql.SQL("COALESCE(title, id) ILIKE %s"))
        params.append(f"%{query.strip()}%")

    decoded = decode_thread_cursor(cursor) if cursor else None
    if decoded is not None:
        cur_updated, cur_tid = decoded
        clauses.append(sql.SQL("(updated_at, id) < (%s, %s)"))
        params.extend([cur_updated, cur_tid])

    params.append(limit + 1)
    stmt = sql.SQL(
        """
        SELECT id AS thread_id, user_id, active_role, title, last_message_preview,
               message_count, archived, created_at, updated_at
        FROM chatbot.chat_thread
        WHERE {where_clause}
        ORDER BY updated_at DESC, id DESC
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
    parent_message_id: int | None = None,
    branch_id: str = "main",
) -> dict[str, Any]:
    """Append message with monotonic per-thread sequence and update thread preview/count in one tx."""
    preview = content.strip().replace("\n", " ")[:240]
    async with conn.cursor() as cur:
        await cur.execute(
            """
            UPDATE chatbot.chat_thread
            SET message_count = message_count + 1,
                version = COALESCE(version, 1) + 1,
                last_message_preview = CASE WHEN %s <> '' THEN %s ELSE last_message_preview END,
                updated_at = NOW()
            WHERE id = %s AND user_id = %s
            RETURNING message_count AS seq
            """,
            (preview, preview, thread_id, user_id),
        )
        seq_row = await cur.fetchone()
        next_seq = int(seq_row["seq"]) if seq_row else 1

        await cur.execute(
            """
            INSERT INTO chatbot.chat_message (
                thread_id, user_id, role, content, tool_events, structured, hitl_id, sequence,
                parent_message_id, branch_id
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s::uuid, %s, %s, %s)
            RETURNING id AS message_id, thread_id, user_id, role, content,
                      tool_events, structured AS cards, hitl_id, created_at, sequence,
                      parent_message_id, branch_id, superseded
            """,
            (
                thread_id,
                user_id,
                role,
                content,
                Jsonb(tool_events or []),
                Jsonb(cards or []),
                hitl_id,
                next_seq,
                parent_message_id,
                branch_id,
            ),
        )
        row = await cur.fetchone()
        assert row is not None
        return dict(row)


async def supersede_message_branch(
    conn: AsyncConnection[Any],
    *,
    thread_id: str,
    user_id: int,
    message_id: int,
) -> None:
    """Mark an edited message (and any later messages in that thread) as superseded without deleting history."""
    async with conn.cursor() as cur:
        await cur.execute(
            """
            UPDATE chatbot.chat_message
            SET superseded = TRUE
            WHERE thread_id = %s
              AND user_id = %s
              AND id >= %s
            """,
            (thread_id, user_id, message_id),
        )


async def list_messages(
    conn: AsyncConnection[Any],
    *,
    thread_id: str,
    user_id: int,
    limit: int = 30,
    offset: int = 0,
) -> list[dict[str, Any]]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT m.id AS message_id, m.thread_id, m.user_id, m.role, m.content,
                   m.tool_events, m.structured AS cards, m.hitl_id, m.created_at, m.sequence,
                   h.status AS hitl_status, h.action_name AS hitl_action_name,
                   h.consequence_summary AS hitl_consequence_summary, h.expires_at AS hitl_expires_at,
                   h.target_ids AS hitl_target_ids, h.decided_at AS hitl_decided_at
            FROM chatbot.chat_message m
            LEFT JOIN chatbot.hitl_request h ON h.hitl_id = m.hitl_id
            WHERE m.thread_id = %s AND m.user_id = %s
            ORDER BY m.sequence ASC
            LIMIT %s OFFSET %s
            """,
            (thread_id, user_id, limit, offset),
        )
        rows = [dict(r) for r in await cur.fetchall()]
    for r in rows:
        r["cards"] = _truncate_structured(r.get("cards"))
    return rows


async def list_messages_paginated(
    conn: AsyncConnection[Any],
    *,
    thread_id: str,
    user_id: int,
    limit: int = 30,
    before_cursor: str | None = None,
) -> tuple[list[dict[str, Any]], str | None, bool]:
    """Fetch latest messages first (DESC keyset on sequence), returning chronological slice (< 100 KB)."""
    clauses: list[sql.Composable] = [sql.SQL("m.thread_id = %s"), sql.SQL("m.user_id = %s")]
    params: list[Any] = [thread_id, user_id]

    before_seq = decode_id_cursor(before_cursor) if before_cursor else None
    if before_seq is not None:
        clauses.append(sql.SQL("m.sequence < %s"))
        params.append(before_seq)

    params.append(limit + 1)
    stmt = sql.SQL(
        """
        SELECT m.id AS message_id, m.thread_id, m.user_id, m.role, m.content,
               m.tool_events, m.structured AS cards, m.hitl_id, m.created_at, m.sequence,
               h.status AS hitl_status, h.action_name AS hitl_action_name,
               h.consequence_summary AS hitl_consequence_summary, h.expires_at AS hitl_expires_at,
               h.target_ids AS hitl_target_ids, h.decided_at AS hitl_decided_at
        FROM chatbot.chat_message m
        LEFT JOIN chatbot.hitl_request h ON h.hitl_id = m.hitl_id
        WHERE {where_clause}
        ORDER BY m.sequence DESC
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
        next_cursor = encode_id_cursor(int(slice_desc[-1]["sequence"]))
    slice_desc.reverse()
    for r in slice_desc:
        r["cards"] = _truncate_structured(r.get("cards"))
    return slice_desc, next_cursor, has_more


async def list_messages_after_sequence(
    conn: AsyncConnection[Any],
    *,
    thread_id: str,
    user_id: int,
    after_sequence: int = 0,
    limit: int = 50,
) -> list[dict[str, Any]]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT m.id AS message_id, m.thread_id, m.user_id, m.role, m.content,
                   m.tool_events, m.structured AS cards, m.hitl_id, m.created_at, m.sequence,
                   h.status AS hitl_status, h.action_name AS hitl_action_name,
                   h.consequence_summary AS hitl_consequence_summary, h.expires_at AS hitl_expires_at,
                   h.target_ids AS hitl_target_ids, h.decided_at AS hitl_decided_at
            FROM chatbot.chat_message m
            LEFT JOIN chatbot.hitl_request h ON h.hitl_id = m.hitl_id
            WHERE m.thread_id = %s AND m.user_id = %s AND m.sequence > %s
            ORDER BY m.sequence ASC
            LIMIT %s
            """,
            (thread_id, user_id, after_sequence, limit),
        )
        rows = [dict(r) for r in await cur.fetchall()]
    for r in rows:
        r["cards"] = _truncate_structured(r.get("cards"))
    return rows


async def delete_user_chat_history(conn: AsyncConnection[Any], user_id: int) -> dict[str, int]:
    async with conn.cursor() as cur:
        await cur.execute("DELETE FROM chatbot.chat_message WHERE user_id = %s", (user_id,))
        msg_cnt = cur.rowcount
        await cur.execute("DELETE FROM chatbot.chat_thread WHERE user_id = %s", (user_id,))
        thread_cnt = cur.rowcount
    return {"messages_deleted": msg_cnt, "threads_deleted": thread_cnt}

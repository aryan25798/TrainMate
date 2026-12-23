"""Repository for chatbot.run_step — single status source for tool steps, cards, and crash recovery."""

from __future__ import annotations

from typing import Any

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb

VALID_STEP_STATUSES = frozenset({"pending", "running", "succeeded", "failed", "cancelled"})


async def create_run_step(
    conn: AsyncConnection[Any],
    *,
    thread_id: str,
    user_id: int,
    request_id: str,
    step_name: str,
    tool_name: str | None = None,
    idempotency_key: str | None = None,
    input_summary: dict[str, Any] | None = None,
    status: str = "running",
) -> dict[str, Any]:
    safe_status = status if status in VALID_STEP_STATUSES else "running"
    async with conn.cursor() as cur:
        await cur.execute(
            """
            INSERT INTO chatbot.run_step (
                thread_id, user_id, request_id, idempotency_key,
                step_name, tool_name, status, input_summary
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING *
            """,
            (
                thread_id,
                user_id,
                request_id,
                idempotency_key,
                step_name[:120],
                tool_name,
                safe_status,
                Jsonb(input_summary or {}),
            ),
        )
        row = await cur.fetchone()
        assert row is not None
        return dict(row)


async def finish_run_step(
    conn: AsyncConnection[Any],
    step_id: str,
    *,
    status: str,
    output_summary: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    safe_status = status if status in VALID_STEP_STATUSES else "failed"
    async with conn.cursor() as cur:
        await cur.execute(
            """
            UPDATE chatbot.run_step
            SET status = %s,
                output_summary = %s,
                finished_at = NOW()
            WHERE step_id = %s::uuid
            RETURNING *
            """,
            (safe_status, Jsonb(output_summary or {}), step_id),
        )
        row = await cur.fetchone()
        return dict(row) if row else None


async def list_run_steps_for_request(
    conn: AsyncConnection[Any],
    *,
    thread_id: str,
    user_id: int,
    request_id: str,
) -> list[dict[str, Any]]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT *
            FROM chatbot.run_step
            WHERE thread_id = %s
              AND user_id = %s
              AND request_id = %s
            ORDER BY started_at ASC
            """,
            (thread_id, user_id, request_id),
        )
        return [dict(r) for r in await cur.fetchall()]

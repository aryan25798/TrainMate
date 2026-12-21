"""Bulk job & item repository for chunked, resumable, undoable bulk operations."""

from __future__ import annotations

from typing import Any

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb


async def create_bulk_job(
    conn: AsyncConnection[Any],
    *,
    hitl_id: str | None,
    snapshot_id: str | None,
    thread_id: str,
    user_id: int,
    actor_role: str,
    entity: str,
    operation: str,
    payload: dict[str, Any],
    content_hash: str,
    chunk_size: int,
    total_rows: int,
) -> dict[str, Any]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            INSERT INTO chatbot.bulk_job (
                hitl_id, snapshot_id, thread_id, user_id, actor_role,
                entity, operation, payload, content_hash, status,
                chunk_size, total_rows, started_at
            )
            VALUES (%s::uuid, %s::uuid, %s, %s, %s, %s, %s, %s, %s, 'RUNNING', %s, %s, NOW())
            RETURNING *
            """,
            (
                hitl_id,
                snapshot_id,
                thread_id,
                user_id,
                actor_role,
                entity,
                operation,
                Jsonb(payload),
                content_hash,
                chunk_size,
                total_rows,
            ),
        )
        row = await cur.fetchone()
        assert row is not None
        return dict(row)


async def insert_bulk_items_batch(
    conn: AsyncConnection[Any],
    items: list[dict[str, Any]],
) -> None:
    if not items:
        return
    async with conn.cursor() as cur:
        await cur.executemany(
            """
            INSERT INTO chatbot.bulk_job_item (
                job_id, chunk_index, row_index, entity_id,
                idempotency_key, status, proposed_values
            )
            VALUES (%s::uuid, %s, %s, %s, %s, 'PENDING', %s)
            ON CONFLICT (job_id, row_index) DO NOTHING
            """,
            [
                (
                    it["job_id"],
                    int(it["chunk_index"]),
                    int(it["row_index"]),
                    it.get("entity_id"),
                    str(it["idempotency_key"]),
                    Jsonb(it.get("proposed_values") or {}),
                )
                for it in items
            ],
        )


async def get_bulk_job(conn: AsyncConnection[Any], job_id: str) -> dict[str, Any] | None:
    async with conn.cursor() as cur:
        await cur.execute(
            "SELECT * FROM chatbot.bulk_job WHERE job_id = %s::uuid",
            (job_id,),
        )
        row = await cur.fetchone()
        return dict(row) if row else None


async def find_overlapping_active_job(
    conn: AsyncConnection[Any],
    *,
    entity: str,
    entity_ids: list[int],
    exclude_job_id: str | None = None,
) -> dict[str, Any] | None:
    if not entity_ids:
        return None
    async with conn.cursor() as cur:
        if exclude_job_id:
            await cur.execute(
                """
                SELECT j.job_id, j.operation, j.status
                FROM chatbot.bulk_job j
                JOIN chatbot.bulk_job_item i ON i.job_id = j.job_id
                WHERE j.entity = %s
                  AND j.status IN ('PENDING', 'RUNNING')
                  AND j.job_id <> %s::uuid
                  AND i.status = 'PENDING'
                  AND i.entity_id = ANY(%s)
                LIMIT 1
                """,
                (entity, exclude_job_id, entity_ids),
            )
        else:
            await cur.execute(
                """
                SELECT j.job_id, j.operation, j.status
                FROM chatbot.bulk_job j
                JOIN chatbot.bulk_job_item i ON i.job_id = j.job_id
                WHERE j.entity = %s
                  AND j.status IN ('PENDING', 'RUNNING')
                  AND i.status = 'PENDING'
                  AND i.entity_id = ANY(%s)
                LIMIT 1
                """,
                (entity, entity_ids),
            )
        row = await cur.fetchone()
        return dict(row) if row else None


async def list_chunk_items(
    conn: AsyncConnection[Any],
    *,
    job_id: str,
    chunk_index: int,
    only_pending: bool = True,
) -> list[dict[str, Any]]:
    async with conn.cursor() as cur:
        if only_pending:
            await cur.execute(
                """
                SELECT *
                FROM chatbot.bulk_job_item
                WHERE job_id = %s::uuid AND chunk_index = %s AND status = 'PENDING'
                ORDER BY row_index ASC
                """,
                (job_id, chunk_index),
            )
        else:
            await cur.execute(
                """
                SELECT *
                FROM chatbot.bulk_job_item
                WHERE job_id = %s::uuid AND chunk_index = %s
                ORDER BY row_index ASC
                """,
                (job_id, chunk_index),
            )
        return [dict(r) for r in await cur.fetchall()]


async def list_job_items(
    conn: AsyncConnection[Any],
    *,
    job_id: str,
    status: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[dict[str, Any]]:
    async with conn.cursor() as cur:
        if status:
            await cur.execute(
                """
                SELECT *
                FROM chatbot.bulk_job_item
                WHERE job_id = %s::uuid AND status = %s
                ORDER BY row_index ASC
                LIMIT %s OFFSET %s
                """,
                (job_id, status, limit, offset),
            )
        else:
            await cur.execute(
                """
                SELECT *
                FROM chatbot.bulk_job_item
                WHERE job_id = %s::uuid
                ORDER BY row_index ASC
                LIMIT %s OFFSET %s
                """,
                (job_id, limit, offset),
            )
        return [dict(r) for r in await cur.fetchall()]


async def mark_item_result(
    conn: AsyncConnection[Any],
    *,
    item_id: int,
    status: str,
    previous_state: dict[str, Any] | None = None,
    result_state: dict[str, Any] | None = None,
    error_reason: str | None = None,
    entity_id: int | None = None,
) -> None:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            UPDATE chatbot.bulk_job_item
            SET status = %s,
                entity_id = COALESCE(%s, entity_id),
                previous_state = COALESCE(%s, previous_state),
                result_state = COALESCE(%s, result_state),
                error_reason = %s,
                processed_at = NOW()
            WHERE item_id = %s
            """,
            (
                status,
                entity_id,
                Jsonb(previous_state) if previous_state is not None else None,
                Jsonb(result_state) if result_state is not None else None,
                error_reason,
                item_id,
            ),
        )


async def recompute_job_counts_in_tx(
    conn: AsyncConnection[Any],
    *,
    job_id: str,
    last_committed_chunk: int | None = None,
) -> dict[str, int]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT
                COUNT(*)::int AS total_rows,
                COUNT(*) FILTER (WHERE status IN ('SUCCEEDED', 'FAILED', 'SKIPPED'))::int AS processed_rows,
                COUNT(*) FILTER (WHERE status = 'SUCCEEDED')::int AS succeeded_rows,
                COUNT(*) FILTER (WHERE status = 'FAILED')::int AS failed_rows,
                COUNT(*) FILTER (WHERE status = 'SKIPPED')::int AS skipped_rows
            FROM chatbot.bulk_job_item
            WHERE job_id = %s::uuid
            """,
            (job_id,),
        )
        counts = dict(await cur.fetchone() or {})
        if last_committed_chunk is not None:
            await cur.execute(
                """
                UPDATE chatbot.bulk_job
                SET processed_rows = %s,
                    succeeded_rows = %s,
                    failed_rows = %s,
                    skipped_rows = %s,
                    last_committed_chunk = GREATEST(last_committed_chunk, %s)
                WHERE job_id = %s::uuid
                """,
                (
                    counts.get("processed_rows", 0),
                    counts.get("succeeded_rows", 0),
                    counts.get("failed_rows", 0),
                    counts.get("skipped_rows", 0),
                    last_committed_chunk,
                    job_id,
                ),
            )
        return {k: int(v) for k, v in counts.items()}


async def finalize_bulk_job(
    conn: AsyncConnection[Any],
    *,
    job_id: str,
    status: str,
    stored_summary: dict[str, Any],
) -> dict[str, Any]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            UPDATE chatbot.bulk_job
            SET status = %s,
                stored_summary = %s,
                completed_at = NOW()
            WHERE job_id = %s::uuid
            RETURNING *
            """,
            (status, Jsonb(stored_summary), job_id),
        )
        row = await cur.fetchone()
        assert row is not None
        return dict(row)


async def list_active_bulk_jobs_for_thread(
    conn: AsyncConnection[Any],
    *,
    thread_id: str,
    user_id: int,
) -> list[dict[str, Any]]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT job_id, hitl_id, entity, operation, status,
                   total_rows, processed_rows, succeeded_rows, failed_rows, skipped_rows,
                   last_committed_chunk, created_at
            FROM chatbot.bulk_job
            WHERE thread_id = %s
              AND user_id = %s
              AND status IN ('PENDING', 'RUNNING')
            ORDER BY created_at DESC
            LIMIT 10
            """,
            (thread_id, user_id),
        )
        return [dict(r) for r in await cur.fetchall()]

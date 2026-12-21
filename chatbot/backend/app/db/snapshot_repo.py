"""Record snapshot repository (pinned referents, content hashing, and data-quality reports)."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import Any

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb

from app.auth.models import CallerContext
from app.db import cohort_repo, trainer_repo


def compute_content_hash(rows_meta: list[tuple[int, int, str]]) -> str:
    """Deterministic SHA-256 over ordered (entity_id, version, deleted_at_iso)."""
    canonical = json.dumps(sorted(rows_meta, key=lambda x: x[0]), separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def compute_payload_hash(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


async def create_snapshot(
    conn: AsyncConnection[Any],
    *,
    thread_id: str,
    user_id: int,
    actor_role: str,
    entity: str,
    filters: dict[str, Any],
    filter_summary: str,
    definition_used: str,
    total_count: int,
    content_hash: str,
    record_ids: list[int],
    sample_rows: list[dict[str, Any]],
    data_quality: dict[str, Any],
    ttl_seconds: int = 1800,
) -> dict[str, Any]:
    expires_at = datetime.now(UTC) + timedelta(seconds=ttl_seconds)
    stored_ids = record_ids[:50000]
    async with conn.cursor() as cur:
        await cur.execute(
            """
            INSERT INTO chatbot.record_snapshot (
                thread_id, user_id, actor_role, entity, filters, filter_summary,
                definition_used, total_count, content_hash, record_ids,
                sample_rows, data_quality, expires_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING *
            """,
            (
                thread_id,
                user_id,
                actor_role,
                entity,
                Jsonb(filters),
                filter_summary,
                definition_used,
                total_count,
                content_hash,
                stored_ids,
                Jsonb(sample_rows[:20]),
                Jsonb(data_quality),
                expires_at,
            ),
        )
        row = await cur.fetchone()
        assert row is not None
        return dict(row)


async def get_snapshot(
    conn: AsyncConnection[Any],
    snapshot_id: str,
    *,
    user_id: int | None = None,
) -> dict[str, Any] | None:
    async with conn.cursor() as cur:
        if user_id is not None:
            await cur.execute(
                "SELECT * FROM chatbot.record_snapshot WHERE snapshot_id = %s::uuid AND user_id = %s",
                (snapshot_id, user_id),
            )
        else:
            await cur.execute(
                "SELECT * FROM chatbot.record_snapshot WHERE snapshot_id = %s::uuid",
                (snapshot_id,),
            )
        row = await cur.fetchone()
        return dict(row) if row else None


async def get_latest_snapshot_for_thread(
    conn: AsyncConnection[Any],
    *,
    thread_id: str,
    user_id: int,
    entity: str | None = None,
) -> dict[str, Any] | None:
    async with conn.cursor() as cur:
        if entity:
            await cur.execute(
                """
                SELECT *
                FROM chatbot.record_snapshot
                WHERE thread_id = %s AND user_id = %s AND entity = %s
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (thread_id, user_id, entity),
            )
        else:
            await cur.execute(
                """
                SELECT *
                FROM chatbot.record_snapshot
                WHERE thread_id = %s AND user_id = %s
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (thread_id, user_id),
            )
        row = await cur.fetchone()
        return dict(row) if row else None


async def get_snapshot_rows_page(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    snapshot: dict[str, Any],
    *,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    entity = str(snapshot["entity"])
    ids = list(snapshot.get("record_ids") or [])
    page_ids = ids[offset : offset + limit]
    rows: list[dict[str, Any]] = []
    if entity == "trainer" and page_ids:
        rows = await trainer_repo.search_trainers_scoped(
            conn, caller, ids=page_ids, include_deleted=True, limit=limit, offset=0
        )
    elif entity == "cohort" and page_ids:
        rows = await cohort_repo.search_cohorts(conn, caller, ids=page_ids, include_deleted=True, limit=limit, offset=0)
    return {
        "snapshot_id": str(snapshot["snapshot_id"]),
        "entity": entity,
        "filter_summary": snapshot.get("filter_summary", ""),
        "total_count": int(snapshot.get("total_count") or len(ids)),
        "offset": offset,
        "limit": limit,
        "rows": rows,
        "has_more": (offset + limit) < int(snapshot.get("total_count") or len(ids)),
    }


async def compute_trainer_data_quality(conn: AsyncConnection[Any]) -> dict[str, Any]:
    """Flag duplicate names, zero-year trainers, empty skills, and workload/open-cohort drift."""
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT LOWER(BTRIM(u.name)) AS name_key, COUNT(*)::int AS cnt
            FROM public.trainer t
            JOIN public.users u ON u.user_id = t.user_id
            WHERE t.deleted_at IS NULL
            GROUP BY LOWER(BTRIM(u.name))
            HAVING COUNT(*) > 1
            ORDER BY cnt DESC, name_key ASC
            LIMIT 20
            """
        )
        dup_names = [dict(r) for r in await cur.fetchall()]

        await cur.execute(
            """
            SELECT COUNT(*)::int AS cnt
            FROM public.trainer
            WHERE deleted_at IS NULL AND COALESCE(experience_years, 0) <= 0
            """
        )
        zero_exp_row = await cur.fetchone()
        zero_exp = int(zero_exp_row["cnt"]) if zero_exp_row else 0

        await cur.execute(
            """
            SELECT COUNT(*)::int AS cnt
            FROM public.trainer
            WHERE deleted_at IS NULL AND BTRIM(COALESCE(skill_set, '')) = ''
            """
        )
        empty_skills_row = await cur.fetchone()
        empty_skills = int(empty_skills_row["cnt"]) if empty_skills_row else 0

        await cur.execute(
            """
            SELECT COUNT(*)::int AS cnt
            FROM (
                SELECT t.trainer_id, t.current_workload,
                       COUNT(c.cohort_id) FILTER (
                           WHERE c.deleted_at IS NULL AND c.status NOT IN ('COMPLETED', 'CANCELLED')
                       ) AS open_cohorts
                FROM public.trainer t
                LEFT JOIN public.cohort c ON c.assigned_trainer_id = t.trainer_id
                WHERE t.deleted_at IS NULL
                GROUP BY t.trainer_id, t.current_workload
                HAVING t.current_workload <> COUNT(c.cohort_id) FILTER (
                    WHERE c.deleted_at IS NULL AND c.status NOT IN ('COMPLETED', 'CANCELLED')
                )
            ) d
            """
        )
        drift_row = await cur.fetchone()
        drift_count = int(drift_row["cnt"]) if drift_row else 0

        await cur.execute(
            """
            SELECT COUNT(*)::int AS cnt
            FROM public.cohort c
            JOIN public.trainer t ON t.trainer_id = c.assigned_trainer_id
            WHERE c.deleted_at IS NULL AND t.deleted_at IS NOT NULL
            """
        )
        soft_del_ref_row = await cur.fetchone()
        soft_del_refs = int(soft_del_ref_row["cnt"]) if soft_del_ref_row else 0

    return {
        "duplicate_names": dup_names,
        "zero_experience_count": zero_exp,
        "empty_skills_count": empty_skills,
        "workload_drift_count": drift_count,
        "cohorts_referencing_soft_deleted_trainers": soft_del_refs,
    }

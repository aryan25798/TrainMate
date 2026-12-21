"""Trainer repository with soft-delete, dual workload/open-cohort counts, keyset paging, and lock ordering."""

from __future__ import annotations

from datetime import date
from typing import Any

from psycopg import AsyncConnection, sql

from app.auth.models import CallerContext, Role

OPEN_COHORT_STATUSES = ("COMPLETED", "CANCELLED")


async def list_all_trainers(
    conn: AsyncConnection[dict[str, Any]],
    *,
    include_deleted: bool = False,
) -> list[dict[str, Any]]:
    where_clause = sql.SQL("") if include_deleted else sql.SQL("WHERE t.deleted_at IS NULL")
    stmt = sql.SQL(
        """
        SELECT t.*, u.name, u.email,
               COALESCE((
                   SELECT COUNT(*)::int FROM public.cohort c
                   WHERE c.assigned_trainer_id = t.trainer_id
                     AND c.deleted_at IS NULL
                     AND c.status NOT IN ('COMPLETED', 'CANCELLED')
               ), 0) AS open_cohort_count
        FROM public.trainer t
        JOIN public.users u ON u.user_id = t.user_id
        {where_clause}
        ORDER BY t.trainer_id ASC
        """
    ).format(where_clause=where_clause)
    async with conn.cursor() as cur:
        await cur.execute(stmt)
        rows = [dict(r) for r in await cur.fetchall()]
    for r in rows:
        r["has_active_cohort"] = int(r.get("open_cohort_count") or 0) > 0
    return rows


def _build_trainer_filters(
    caller: CallerContext,
    *,
    query: str | None = None,
    skill: str | None = None,
    skill_contains: str | None = None,
    only_available: bool = False,
    ids: list[int] | None = None,
    name_contains: str | None = None,
    workload_eq: int | None = None,
    workload_lt: int | None = None,
    workload_gt: int | None = None,
    has_active_cohort: bool | None = None,
    available_on: date | None = None,
    include_deleted: bool = False,
    only_deleted: bool = False,
    enforce_coach_scope: bool = True,
) -> tuple[list[sql.Composable], list[Any]]:
    clauses: list[sql.Composable] = []
    params: list[Any] = []

    if only_deleted:
        clauses.append(sql.SQL("t.deleted_at IS NOT NULL"))
    elif not include_deleted:
        clauses.append(sql.SQL("t.deleted_at IS NULL"))

    if caller.role == Role.TRAINER:
        clauses.append(sql.SQL("t.trainer_id = %s"))
        params.append(caller.trainer_id or -1)
    elif caller.role == Role.COACH and enforce_coach_scope:
        clauses.append(
            sql.SQL(
                """(
                EXISTS (
                    SELECT 1 FROM public.cohort c
                    WHERE c.deleted_at IS NULL
                      AND c.coach_user_id = %s
                      AND c.assigned_trainer_id = t.trainer_id
                )
                OR EXISTS (
                    SELECT 1 FROM public.cohort c2
                    WHERE c2.deleted_at IS NULL
                      AND c2.coach_user_id = %s
                      AND c2.status IN ('PENDING', 'UNASSIGNED', 'ASSIGNED')
                )
            )"""
            )
        )
        params.extend([caller.user_id, caller.user_id])

    if ids:
        clauses.append(sql.SQL("t.trainer_id = ANY(%s)"))
        params.append([int(i) for i in ids])
    if query:
        like = f"%{query.strip()}%"
        clauses.append(sql.SQL("(u.name ILIKE %s OR u.email ILIKE %s OR t.skill_set ILIKE %s)"))
        params.extend([like, like, like])
    if name_contains:
        clauses.append(sql.SQL("u.name ILIKE %s"))
        params.append(f"%{name_contains.strip()}%")
    eff_skill = skill_contains or skill
    if eff_skill:
        clauses.append(sql.SQL("t.skill_set ILIKE %s"))
        params.append(f"%{eff_skill.strip()}%")
    if only_available:
        clauses.append(sql.SQL("t.current_workload < t.max_workload AND t.available_till >= CURRENT_DATE"))
    if available_on is not None:
        clauses.append(sql.SQL("t.available_from <= %s AND t.available_till >= %s"))
        params.extend([available_on, available_on])
    if workload_eq is not None:
        clauses.append(sql.SQL("t.current_workload = %s"))
        params.append(int(workload_eq))
    if workload_lt is not None:
        clauses.append(sql.SQL("t.current_workload < %s"))
        params.append(int(workload_lt))
    if workload_gt is not None:
        clauses.append(sql.SQL("t.current_workload > %s"))
        params.append(int(workload_gt))
    if has_active_cohort is True:
        clauses.append(
            sql.SQL(
                """EXISTS (
                    SELECT 1 FROM public.cohort c_act
                    WHERE c_act.assigned_trainer_id = t.trainer_id
                      AND c_act.deleted_at IS NULL
                      AND c_act.status NOT IN ('COMPLETED', 'CANCELLED')
                )"""
            )
        )
    elif has_active_cohort is False:
        clauses.append(
            sql.SQL(
                """NOT EXISTS (
                    SELECT 1 FROM public.cohort c_act
                    WHERE c_act.assigned_trainer_id = t.trainer_id
                      AND c_act.deleted_at IS NULL
                      AND c_act.status NOT IN ('COMPLETED', 'CANCELLED')
                )"""
            )
        )

    return clauses, params


async def count_trainers_filtered(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    **filters: Any,
) -> int:
    clauses, params = _build_trainer_filters(caller, **filters)
    where_sql = sql.SQL("WHERE ") + sql.SQL(" AND ").join(clauses) if clauses else sql.SQL("")
    stmt = sql.SQL(
        """
        SELECT COUNT(*)::int AS cnt
        FROM public.trainer t
        JOIN public.users u ON u.user_id = t.user_id
        {where_clause}
        """
    ).format(where_clause=where_sql)
    async with conn.cursor() as cur:
        await cur.execute(stmt, params)
        row = await cur.fetchone()
        return int(row["cnt"]) if row else 0


async def select_trainer_meta_filtered(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    *,
    max_rows: int = 50000,
    **filters: Any,
) -> list[dict[str, Any]]:
    """Return ordered (trainer_id, version, deleted_at) for snapshot hashing & reconciliation."""
    clauses, params = _build_trainer_filters(caller, **filters)
    where_sql = sql.SQL("WHERE ") + sql.SQL(" AND ").join(clauses) if clauses else sql.SQL("")
    params.append(max_rows)
    stmt = sql.SQL(
        """
        SELECT t.trainer_id, t.version, t.deleted_at
        FROM public.trainer t
        JOIN public.users u ON u.user_id = t.user_id
        {where_clause}
        ORDER BY t.trainer_id ASC
        LIMIT %s
        """
    ).format(where_clause=where_sql)
    async with conn.cursor() as cur:
        await cur.execute(stmt, params)
        return [dict(r) for r in await cur.fetchall()]


async def search_trainers_scoped(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    *,
    query: str | None = None,
    skill: str | None = None,
    skill_contains: str | None = None,
    only_available: bool = False,
    ids: list[int] | None = None,
    name_contains: str | None = None,
    workload_eq: int | None = None,
    workload_lt: int | None = None,
    workload_gt: int | None = None,
    has_active_cohort: bool | None = None,
    available_on: date | None = None,
    include_deleted: bool = False,
    only_deleted: bool = False,
    after_id: int | None = None,
    limit: int = 20,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """Search trainers enforcing role scope, soft-delete exclusion, and stable trainer_id ASC ordering."""
    clauses, params = _build_trainer_filters(
        caller,
        query=query,
        skill=skill,
        skill_contains=skill_contains,
        only_available=only_available,
        ids=ids,
        name_contains=name_contains,
        workload_eq=workload_eq,
        workload_lt=workload_lt,
        workload_gt=workload_gt,
        has_active_cohort=has_active_cohort,
        available_on=available_on,
        include_deleted=include_deleted,
        only_deleted=only_deleted,
    )
    if after_id is not None:
        clauses.append(sql.SQL("t.trainer_id > %s"))
        params.append(int(after_id))

    where_sql = sql.SQL("WHERE ") + sql.SQL(" AND ").join(clauses) if clauses else sql.SQL("")
    params.extend([limit, offset if after_id is None else 0])

    stmt = sql.SQL(
        """
        SELECT t.*, u.name, u.email,
               COALESCE((
                   SELECT COUNT(*)::int FROM public.cohort c
                   WHERE c.assigned_trainer_id = t.trainer_id
                     AND c.deleted_at IS NULL
                     AND c.status NOT IN ('COMPLETED', 'CANCELLED')
               ), 0) AS open_cohort_count
        FROM public.trainer t
        JOIN public.users u ON u.user_id = t.user_id
        {where_clause}
        ORDER BY t.trainer_id ASC
        LIMIT %s OFFSET %s
        """
    ).format(where_clause=where_sql)
    async with conn.cursor() as cur:
        await cur.execute(stmt, params)
        rows = [dict(r) for r in await cur.fetchall()]
    for r in rows:
        r["has_active_cohort"] = int(r.get("open_cohort_count") or 0) > 0
    return rows


async def get_trainer_by_id(
    conn: AsyncConnection[dict[str, Any]],
    trainer_id: int,
    *,
    for_update: bool = False,
    include_deleted: bool = False,
) -> dict[str, Any] | None:
    lock_clause = sql.SQL("FOR UPDATE OF t") if for_update else sql.SQL("")
    del_clause = sql.SQL("") if include_deleted else sql.SQL("AND t.deleted_at IS NULL")
    stmt = sql.SQL(
        """
        SELECT t.*, u.name, u.email,
               COALESCE((
                   SELECT COUNT(*)::int FROM public.cohort c
                   WHERE c.assigned_trainer_id = t.trainer_id
                     AND c.deleted_at IS NULL
                     AND c.status NOT IN ('COMPLETED', 'CANCELLED')
               ), 0) AS open_cohort_count
        FROM public.trainer t
        JOIN public.users u ON u.user_id = t.user_id
        WHERE t.trainer_id = %s
        {del_clause}
        {lock_clause}
        """
    ).format(del_clause=del_clause, lock_clause=lock_clause)
    async with conn.cursor() as cur:
        await cur.execute(stmt, (trainer_id,))
        row = await cur.fetchone()
        if row is None:
            return None
        out = dict(row)
        out["has_active_cohort"] = int(out.get("open_cohort_count") or 0) > 0
        return out


async def lock_trainers_ordered(
    conn: AsyncConnection[Any],
    trainer_ids: list[int],
    *,
    include_deleted: bool = False,
    skip_locked: bool = False,
) -> dict[int, dict[str, Any]]:
    """Lock multiple trainers in strict ascending trainer_id order to prevent deadlocks."""
    unique_ids = sorted({tid for tid in trainer_ids if tid is not None})
    if not unique_ids:
        return {}
    del_clause = sql.SQL("") if include_deleted else sql.SQL("AND t.deleted_at IS NULL")
    lock_clause = sql.SQL("FOR UPDATE OF t SKIP LOCKED") if skip_locked else sql.SQL("FOR UPDATE OF t")
    stmt = sql.SQL(
        """
        SELECT t.*, u.name, u.email
        FROM public.trainer t
        JOIN public.users u ON u.user_id = t.user_id
        WHERE t.trainer_id = ANY(%s)
        {del_clause}
        ORDER BY t.trainer_id ASC
        {lock_clause}
        """
    ).format(del_clause=del_clause, lock_clause=lock_clause)
    async with conn.cursor() as cur:
        await cur.execute(stmt, (unique_ids,))
        rows = await cur.fetchall()
    return {int(r["trainer_id"]): dict(r) for r in rows}


async def adjust_trainer_workload(
    conn: AsyncConnection[Any],
    trainer_id: int,
    delta: int,
    updated_by: int,
) -> dict[str, Any] | None:
    """Adjust workload with floor of 0, incrementing version and updated_date."""
    async with conn.cursor() as cur:
        await cur.execute(
            """
            UPDATE public.trainer
            SET current_workload = GREATEST(0, current_workload + %s),
                updated_date = NOW(),
                updated_by = %s,
                version = version + 1
            WHERE trainer_id = %s
            RETURNING *
            """,
            (delta, updated_by, trainer_id),
        )
        return await cur.fetchone()


async def recompute_trainer_workloads(
    conn: AsyncConnection[Any],
    trainer_ids: list[int],
    updated_by: int,
) -> dict[int, int]:
    """Recompute current_workload strictly from open non-deleted cohorts in DB."""
    unique_ids = sorted({int(tid) for tid in trainer_ids if tid is not None})
    if not unique_ids:
        return {}
    async with conn.cursor() as cur:
        await cur.execute(
            """
            UPDATE public.trainer t
            SET current_workload = COALESCE((
                    SELECT COUNT(*)::int
                    FROM public.cohort c
                    WHERE c.assigned_trainer_id = t.trainer_id
                      AND c.deleted_at IS NULL
                      AND c.status NOT IN ('COMPLETED', 'CANCELLED')
                ), 0),
                updated_date = NOW(),
                updated_by = %s,
                version = version + 1
            WHERE t.trainer_id = ANY(%s)
            RETURNING t.trainer_id, t.current_workload
            """,
            (updated_by, unique_ids),
        )
        rows = await cur.fetchall()
        return {int(r["trainer_id"]): int(r["current_workload"]) for r in rows}


async def update_trainer_availability(
    conn: AsyncConnection[Any],
    trainer_id: int,
    *,
    available_from: date,
    available_till: date,
    updated_by: int,
) -> dict[str, Any] | None:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            UPDATE public.trainer
            SET available_from = %s,
                available_till = %s,
                updated_date = NOW(),
                updated_by = %s,
                version = version + 1
            WHERE trainer_id = %s AND deleted_at IS NULL
            RETURNING *
            """,
            (available_from, available_till, updated_by, trainer_id),
        )
        return await cur.fetchone()


async def coach_relevant_trainer_ids(conn: AsyncConnection[Any], coach_user_id: int) -> set[int]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT DISTINCT assigned_trainer_id
            FROM public.cohort
            WHERE coach_user_id = %s
              AND assigned_trainer_id IS NOT NULL
              AND deleted_at IS NULL
            """,
            (coach_user_id,),
        )
        rows = await cur.fetchall()
        return {int(r["assigned_trainer_id"]) for r in rows}


async def create_trainer_row(
    conn: AsyncConnection[Any],
    *,
    user_id: int,
    skill_set: str,
    experience_years: float,
    available_from: date,
    available_till: date,
    max_workload: int,
    updated_by: int,
) -> dict[str, Any]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            INSERT INTO public.trainer (
                user_id, skill_set, experience_years, available_from, available_till,
                current_workload, max_workload, updated_date, updated_by, version
            )
            VALUES (%s, %s, %s, %s, %s, 0, %s, NOW(), %s, 0)
            RETURNING *
            """,
            (user_id, skill_set.strip(), experience_years, available_from, available_till, max_workload, updated_by),
        )
        row = await cur.fetchone()
        assert row is not None
        return dict(row)


async def update_trainer_fields(
    conn: AsyncConnection[Any],
    trainer_id: int,
    *,
    skill_set: str | None = None,
    experience_years: float | None = None,
    available_from: date | None = None,
    available_till: date | None = None,
    max_workload: int | None = None,
    updated_by: int,
) -> dict[str, Any] | None:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            UPDATE public.trainer
            SET skill_set = COALESCE(%s, skill_set),
                experience_years = COALESCE(%s, experience_years),
                available_from = COALESCE(%s, available_from),
                available_till = COALESCE(%s, available_till),
                max_workload = COALESCE(%s, max_workload),
                updated_date = NOW(),
                updated_by = %s,
                version = version + 1
            WHERE trainer_id = %s AND deleted_at IS NULL
            RETURNING *
            """,
            (
                skill_set.strip() if skill_set is not None else None,
                experience_years,
                available_from,
                available_till,
                max_workload,
                updated_by,
                trainer_id,
            ),
        )
        row = await cur.fetchone()
        return dict(row) if row else None


async def count_trainer_open_cohorts(conn: AsyncConnection[Any], trainer_id: int) -> int:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT COUNT(*)::int AS cnt
            FROM public.cohort
            WHERE assigned_trainer_id = %s
              AND deleted_at IS NULL
              AND status NOT IN ('COMPLETED', 'CANCELLED')
            """,
            (trainer_id,),
        )
        row = await cur.fetchone()
        return int(row["cnt"]) if row else 0


async def count_trainer_cohort_history(conn: AsyncConnection[Any], trainer_id: int) -> int:
    """Count ANY cohort referencing trainer_id (including completed, cancelled, or soft-deleted)."""
    async with conn.cursor() as cur:
        await cur.execute(
            "SELECT COUNT(*)::int AS cnt FROM public.cohort WHERE assigned_trainer_id = %s",
            (trainer_id,),
        )
        row = await cur.fetchone()
        return int(row["cnt"]) if row else 0


async def unassign_trainer_cohorts(
    conn: AsyncConnection[Any],
    trainer_id: int,
    *,
    updated_by: int,
) -> list[dict[str, Any]]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            UPDATE public.cohort
            SET assigned_trainer_id = NULL,
                status = CASE WHEN status IN ('ASSIGNED', 'ACTIVE') THEN 'UNASSIGNED' ELSE status END,
                allocation_score = NULL,
                allocation_explanation = 'Trainer deleted - cohort unassigned',
                updated_date = NOW(),
                updated_by = %s,
                version = version + 1
            WHERE assigned_trainer_id = %s AND deleted_at IS NULL
            RETURNING cohort_id, cohort_code, coach_user_id, status
            """,
            (updated_by, trainer_id),
        )
        return [dict(r) for r in await cur.fetchall()]


async def soft_delete_trainer_row(
    conn: AsyncConnection[Any],
    trainer_id: int,
    *,
    updated_by: int,
) -> dict[str, Any] | None:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            UPDATE public.trainer
            SET deleted_at = NOW(),
                updated_date = NOW(),
                updated_by = %s,
                version = version + 1
            WHERE trainer_id = %s AND deleted_at IS NULL
            RETURNING *
            """,
            (updated_by, trainer_id),
        )
        row = await cur.fetchone()
        return dict(row) if row else None


async def restore_trainer_row(
    conn: AsyncConnection[Any],
    trainer_id: int,
    *,
    updated_by: int,
) -> dict[str, Any] | None:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            UPDATE public.trainer
            SET deleted_at = NULL,
                updated_date = NOW(),
                updated_by = %s,
                version = version + 1
            WHERE trainer_id = %s AND deleted_at IS NOT NULL
            RETURNING *
            """,
            (updated_by, trainer_id),
        )
        row = await cur.fetchone()
        return dict(row) if row else None


async def delete_trainer_row(conn: AsyncConnection[Any], trainer_id: int) -> bool:
    """Physical hard delete (requires chatbot_hard_delete role and zero cohort history)."""
    async with conn.cursor() as cur:
        await cur.execute("DELETE FROM public.trainer WHERE trainer_id = %s", (trainer_id,))
        return cur.rowcount > 0

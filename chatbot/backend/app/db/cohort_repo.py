"""Cohort repository with soft-delete, stable PK ordering, keyset pagination, and lock ordering."""

from __future__ import annotations

from datetime import date
from typing import Any

from psycopg import AsyncConnection, sql

from app.auth.models import CallerContext, Role


def _build_cohort_filters(
    caller: CallerContext,
    *,
    query: str | None = None,
    status: str | None = None,
    service_line: str | None = None,
    skill_contains: str | None = None,
    ids: list[int] | None = None,
    has_trainer: bool | None = None,
    include_deleted: bool = False,
    only_deleted: bool = False,
) -> tuple[list[sql.Composable], list[Any]]:
    clauses: list[sql.Composable] = []
    params: list[Any] = []

    if only_deleted:
        clauses.append(sql.SQL("c.deleted_at IS NOT NULL"))
    elif not include_deleted:
        clauses.append(sql.SQL("c.deleted_at IS NULL"))

    if caller.role == Role.COACH:
        clauses.append(sql.SQL("c.coach_user_id = %s"))
        params.append(caller.user_id)
    elif caller.role == Role.TRAINER:
        clauses.append(sql.SQL("c.assigned_trainer_id = %s"))
        params.append(caller.trainer_id or -1)

    if ids:
        clauses.append(sql.SQL("c.cohort_id = ANY(%s)"))
        params.append([int(i) for i in ids])
    if query:
        like = f"%{query.strip()}%"
        clauses.append(
            sql.SQL("(c.cohort_code ILIKE %s OR c.required_skill ILIKE %s OR c.location ILIKE %s OR c.stream ILIKE %s)")
        )
        params.extend([like, like, like, like])
    if skill_contains:
        clauses.append(sql.SQL("c.required_skill ILIKE %s"))
        params.append(f"%{skill_contains.strip()}%")
    if status:
        clauses.append(sql.SQL("c.status = %s"))
        params.append(status.strip().upper())
    if service_line:
        clauses.append(sql.SQL("LOWER(c.service_line) = LOWER(%s)"))
        params.append(service_line.strip())
    if has_trainer is True:
        clauses.append(sql.SQL("c.assigned_trainer_id IS NOT NULL"))
    elif has_trainer is False:
        clauses.append(sql.SQL("c.assigned_trainer_id IS NULL"))

    return clauses, params


async def count_cohorts_filtered(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    **filters: Any,
) -> int:
    clauses, params = _build_cohort_filters(caller, **filters)
    where_sql = sql.SQL("WHERE ") + sql.SQL(" AND ").join(clauses) if clauses else sql.SQL("")
    stmt = sql.SQL("SELECT COUNT(*)::int AS cnt FROM public.cohort c {where_clause}").format(where_clause=where_sql)
    async with conn.cursor() as cur:
        await cur.execute(stmt, params)
        row = await cur.fetchone()
        return int(row["cnt"]) if row else 0


async def select_cohort_meta_filtered(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    *,
    max_rows: int = 50000,
    **filters: Any,
) -> list[dict[str, Any]]:
    clauses, params = _build_cohort_filters(caller, **filters)
    where_sql = sql.SQL("WHERE ") + sql.SQL(" AND ").join(clauses) if clauses else sql.SQL("")
    params.append(max_rows)
    stmt = sql.SQL(
        """
        SELECT c.cohort_id, c.version, c.deleted_at
        FROM public.cohort c
        {where_clause}
        ORDER BY c.cohort_id ASC
        LIMIT %s
        """
    ).format(where_clause=where_sql)
    async with conn.cursor() as cur:
        await cur.execute(stmt, params)
        return [dict(r) for r in await cur.fetchall()]


async def search_cohorts(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    *,
    query: str | None = None,
    status: str | None = None,
    service_line: str | None = None,
    skill_contains: str | None = None,
    ids: list[int] | None = None,
    has_trainer: bool | None = None,
    include_deleted: bool = False,
    only_deleted: bool = False,
    after_id: int | None = None,
    limit: int = 20,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """Search cohorts scoped by caller role with stable cohort_id ASC ordering."""
    clauses, params = _build_cohort_filters(
        caller,
        query=query,
        status=status,
        service_line=service_line,
        skill_contains=skill_contains,
        ids=ids,
        has_trainer=has_trainer,
        include_deleted=include_deleted,
        only_deleted=only_deleted,
    )
    if after_id is not None:
        clauses.append(sql.SQL("c.cohort_id > %s"))
        params.append(int(after_id))

    where_sql = sql.SQL("WHERE ") + sql.SQL(" AND ").join(clauses) if clauses else sql.SQL("")
    params.extend([limit, offset if after_id is None else 0])

    stmt = sql.SQL(
        """
        SELECT c.*,
               cu.name AS coach_name, cu.email AS coach_email,
               tu.name AS assigned_trainer_name, tu.email AS assigned_trainer_email,
               (t.deleted_at IS NOT NULL) AS assigned_trainer_deleted
        FROM public.cohort c
        LEFT JOIN public.users cu ON cu.user_id = c.coach_user_id
        LEFT JOIN public.trainer t ON t.trainer_id = c.assigned_trainer_id
        LEFT JOIN public.users tu ON tu.user_id = t.user_id
        {where_clause}
        ORDER BY c.cohort_id ASC
        LIMIT %s OFFSET %s
        """
    ).format(where_clause=where_sql)
    async with conn.cursor() as cur:
        await cur.execute(stmt, params)
        return [dict(r) for r in await cur.fetchall()]


async def get_cohort_by_id(
    conn: AsyncConnection[dict[str, Any]],
    cohort_id: int,
    *,
    for_update: bool = False,
    include_deleted: bool = False,
) -> dict[str, Any] | None:
    lock_clause = sql.SQL("FOR UPDATE OF c") if for_update else sql.SQL("")
    del_clause = sql.SQL("") if include_deleted else sql.SQL("AND c.deleted_at IS NULL")
    stmt = sql.SQL(
        """
        SELECT c.*,
               cu.name AS coach_name, cu.email AS coach_email,
               tu.name AS assigned_trainer_name, tu.email AS assigned_trainer_email,
               t.current_workload AS trainer_current_workload,
               (t.deleted_at IS NOT NULL) AS assigned_trainer_deleted
        FROM public.cohort c
        LEFT JOIN public.users cu ON cu.user_id = c.coach_user_id
        LEFT JOIN public.trainer t ON t.trainer_id = c.assigned_trainer_id
        LEFT JOIN public.users tu ON tu.user_id = t.user_id
        WHERE c.cohort_id = %s
        {del_clause}
        {lock_clause}
        """
    ).format(del_clause=del_clause, lock_clause=lock_clause)
    async with conn.cursor() as cur:
        await cur.execute(stmt, (cohort_id,))
        row = await cur.fetchone()
        return dict(row) if row else None


async def lock_cohorts_ordered(
    conn: AsyncConnection[Any],
    cohort_ids: list[int],
    *,
    include_deleted: bool = False,
    skip_locked: bool = False,
) -> dict[int, dict[str, Any]]:
    unique_ids = sorted({int(cid) for cid in cohort_ids if cid is not None})
    if not unique_ids:
        return {}
    del_clause = sql.SQL("") if include_deleted else sql.SQL("AND c.deleted_at IS NULL")
    lock_clause = sql.SQL("FOR UPDATE OF c SKIP LOCKED") if skip_locked else sql.SQL("FOR UPDATE OF c")
    stmt = sql.SQL(
        """
        SELECT c.*
        FROM public.cohort c
        WHERE c.cohort_id = ANY(%s)
        {del_clause}
        ORDER BY c.cohort_id ASC
        {lock_clause}
        """
    ).format(del_clause=del_clause, lock_clause=lock_clause)
    async with conn.cursor() as cur:
        await cur.execute(stmt, (unique_ids,))
        rows = await cur.fetchall()
    return {int(r["cohort_id"]): dict(r) for r in rows}


async def get_cohort_by_code(
    conn: AsyncConnection[Any],
    cohort_code: str,
    *,
    include_deleted: bool = False,
) -> dict[str, Any] | None:
    del_clause = sql.SQL("") if include_deleted else sql.SQL("AND deleted_at IS NULL")
    stmt = sql.SQL("SELECT * FROM public.cohort WHERE LOWER(cohort_code) = LOWER(%s) {del_clause} LIMIT 1").format(
        del_clause=del_clause
    )
    async with conn.cursor() as cur:
        await cur.execute(stmt, (cohort_code.strip(),))
        return await cur.fetchone()


async def count_completed_cohorts_before(
    conn: AsyncConnection[Any],
    trainer_id: int,
    start_date: date,
) -> int:
    """Parity with CohortRepository.countByAssignedTrainerIdAndEndDateBefore."""
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT COUNT(*) AS cnt
            FROM public.cohort
            WHERE assigned_trainer_id = %s
              AND deleted_at IS NULL
              AND end_date < %s
            """,
            (trainer_id, start_date),
        )
        row = await cur.fetchone()
        return int(row["cnt"]) if row else 0


async def count_completed_cohorts_for_trainers_before(
    conn: AsyncConnection[Any],
    trainer_ids: list[int],
    start_date: date,
) -> dict[int, int]:
    if not trainer_ids:
        return {}
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT assigned_trainer_id, COUNT(*) AS cnt
            FROM public.cohort
            WHERE assigned_trainer_id = ANY(%s)
              AND deleted_at IS NULL
              AND end_date < %s
            GROUP BY assigned_trainer_id
            """,
            (trainer_ids, start_date),
        )
        rows = await cur.fetchall()
        return {int(r["assigned_trainer_id"]): int(r["cnt"]) for r in rows}


async def insert_cohort(
    conn: AsyncConnection[Any],
    *,
    cohort_code: str,
    service_line: str,
    stream: str,
    required_skill: str,
    trainee_count: int,
    start_date: date,
    end_date: date,
    location: str,
    vertical: str,
    coach_user_id: int | None,
    updated_by: int,
) -> dict[str, Any]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            INSERT INTO public.cohort (
                cohort_code, service_line, stream, required_skill,
                trainee_count, start_date, end_date, location,
                vertical, coach_user_id, status, updated_date, updated_by, version
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'PENDING', NOW(), %s, 0)
            RETURNING *
            """,
            (
                cohort_code.strip(),
                service_line.strip(),
                stream.strip(),
                required_skill.strip(),
                trainee_count,
                start_date,
                end_date,
                location.strip(),
                vertical.strip() or "General",
                coach_user_id,
                updated_by,
            ),
        )
        row = await cur.fetchone()
        assert row is not None
        return dict(row)


async def update_cohort_fields(
    conn: AsyncConnection[Any],
    cohort_id: int,
    expected_version: int,
    *,
    service_line: str,
    stream: str,
    required_skill: str,
    trainee_count: int,
    start_date: date,
    end_date: date,
    location: str,
    vertical: str,
    updated_by: int,
) -> dict[str, Any] | None:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            UPDATE public.cohort
            SET service_line = %s,
                stream = %s,
                required_skill = %s,
                trainee_count = %s,
                start_date = %s,
                end_date = %s,
                location = %s,
                vertical = %s,
                updated_date = NOW(),
                updated_by = %s,
                version = version + 1
            WHERE cohort_id = %s AND version = %s AND deleted_at IS NULL
            RETURNING *
            """,
            (
                service_line.strip(),
                stream.strip(),
                required_skill.strip(),
                trainee_count,
                start_date,
                end_date,
                location.strip(),
                vertical.strip() or "General",
                updated_by,
                cohort_id,
                expected_version,
            ),
        )
        return await cur.fetchone()


async def update_cohort_allocation(
    conn: AsyncConnection[Any],
    cohort_id: int,
    *,
    assigned_trainer_id: int | None,
    status: str,
    allocation_score: float | None,
    allocation_explanation: str | None,
    allocation_type: str | None,
    updated_by: int,
) -> dict[str, Any] | None:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            UPDATE public.cohort
            SET assigned_trainer_id = %s,
                status = %s,
                allocation_score = %s,
                allocation_explanation = %s,
                allocation_type = %s,
                allocation_date = NOW(),
                updated_date = NOW(),
                updated_by = %s,
                version = version + 1
            WHERE cohort_id = %s AND deleted_at IS NULL
            RETURNING *
            """,
            (
                assigned_trainer_id,
                status,
                allocation_score,
                allocation_explanation,
                allocation_type,
                updated_by,
                cohort_id,
            ),
        )
        return await cur.fetchone()


async def update_cohort_status_only(
    conn: AsyncConnection[Any],
    cohort_id: int,
    expected_version: int,
    *,
    status: str,
    updated_by: int,
    clear_trainer: bool = False,
    explanation: str | None = None,
) -> dict[str, Any] | None:
    if clear_trainer:
        stmt = """
            UPDATE public.cohort
            SET assigned_trainer_id = NULL,
                allocation_score = NULL,
                allocation_explanation = %s,
                status = %s,
                updated_date = NOW(),
                updated_by = %s,
                version = version + 1
            WHERE cohort_id = %s AND version = %s AND deleted_at IS NULL
            RETURNING *
        """
        params: tuple[Any, ...] = (explanation, status, updated_by, cohort_id, expected_version)
    else:
        stmt = """
            UPDATE public.cohort
            SET status = %s,
                updated_date = NOW(),
                updated_by = %s,
                version = version + 1
            WHERE cohort_id = %s AND version = %s AND deleted_at IS NULL
            RETURNING *
        """
        params = (status, updated_by, cohort_id, expected_version)

    async with conn.cursor() as cur:
        await cur.execute(stmt, params)
        return await cur.fetchone()


async def soft_delete_cohort_row(
    conn: AsyncConnection[Any],
    cohort_id: int,
    *,
    updated_by: int,
) -> dict[str, Any] | None:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            UPDATE public.cohort
            SET deleted_at = NOW(),
                updated_date = NOW(),
                updated_by = %s,
                version = version + 1
            WHERE cohort_id = %s AND deleted_at IS NULL
            RETURNING *
            """,
            (updated_by, cohort_id),
        )
        row = await cur.fetchone()
        return dict(row) if row else None


async def restore_cohort_row(
    conn: AsyncConnection[Any],
    cohort_id: int,
    *,
    updated_by: int,
) -> dict[str, Any] | None:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            UPDATE public.cohort
            SET deleted_at = NULL,
                updated_date = NOW(),
                updated_by = %s,
                version = version + 1
            WHERE cohort_id = %s AND deleted_at IS NOT NULL
            RETURNING *
            """,
            (updated_by, cohort_id),
        )
        row = await cur.fetchone()
        return dict(row) if row else None


async def list_cohorts_by_coach(conn: AsyncConnection[Any], coach_user_id: int) -> list[dict[str, Any]]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT cohort_id, cohort_code, status, required_skill, start_date, end_date
            FROM public.cohort
            WHERE coach_user_id = %s AND deleted_at IS NULL
            ORDER BY cohort_id ASC
            """,
            (coach_user_id,),
        )
        return [dict(r) for r in await cur.fetchall()]


async def reassign_cohort_coach(
    conn: AsyncConnection[Any],
    cohort_id: int,
    new_coach_user_id: int | None,
    *,
    updated_by: int,
) -> dict[str, Any] | None:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            UPDATE public.cohort
            SET coach_user_id = %s,
                updated_date = NOW(),
                updated_by = %s,
                version = version + 1
            WHERE cohort_id = %s AND deleted_at IS NULL
            RETURNING *
            """,
            (new_coach_user_id, updated_by, cohort_id),
        )
        row = await cur.fetchone()
        return dict(row) if row else None


async def delete_cohort_row(conn: AsyncConnection[Any], cohort_id: int) -> bool:
    """Physical hard delete (requires chatbot_hard_delete role)."""
    async with conn.cursor() as cur:
        await cur.execute("DELETE FROM public.cohort WHERE cohort_id = %s RETURNING cohort_id", (cohort_id,))
        row = await cur.fetchone()
        return row is not None

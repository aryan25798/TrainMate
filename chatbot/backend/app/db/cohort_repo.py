"""Cohort repository with pessimistic locking and optimistic version checks."""

from __future__ import annotations

from datetime import date
from typing import Any

from psycopg import AsyncConnection, sql

from app.auth.models import CallerContext, Role


async def search_cohorts(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    *,
    query: str | None = None,
    status: str | None = None,
    service_line: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """Search cohorts scoped by caller role (defense-in-depth alongside RLS)."""
    clauses: list[sql.SQL] = []
    params: list[Any] = []

    if caller.role == Role.COACH:
        clauses.append(sql.SQL("c.coach_user_id = %s"))
        params.append(caller.user_id)
    elif caller.role == Role.TRAINER:
        clauses.append(sql.SQL("c.assigned_trainer_id = %s"))
        params.append(caller.trainer_id or -1)

    if query:
        like = f"%{query.strip()}%"
        clauses.append(
            sql.SQL("(c.cohort_code ILIKE %s OR c.required_skill ILIKE %s OR c.location ILIKE %s OR c.stream ILIKE %s)")
        )
        params.extend([like, like, like, like])
    if status:
        clauses.append(sql.SQL("c.status = %s"))
        params.append(status.strip().upper())
    if service_line:
        clauses.append(sql.SQL("LOWER(c.service_line) = LOWER(%s)"))
        params.append(service_line.strip())

    where_sql = sql.SQL("WHERE ") + sql.SQL(" AND ").join(clauses) if clauses else sql.SQL("")
    params.extend([limit, offset])

    stmt = sql.SQL(
        """
        SELECT c.*,
               cu.name AS coach_name, cu.email AS coach_email,
               tu.name AS assigned_trainer_name, tu.email AS assigned_trainer_email
        FROM public.cohort c
        JOIN public.users cu ON cu.user_id = c.coach_user_id
        LEFT JOIN public.trainer t ON t.trainer_id = c.assigned_trainer_id
        LEFT JOIN public.users tu ON tu.user_id = t.user_id
        {where_clause}
        ORDER BY c.created_date DESC, c.cohort_id DESC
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
) -> dict[str, Any] | None:
    lock_clause = sql.SQL("FOR UPDATE OF c") if for_update else sql.SQL("")
    stmt = sql.SQL(
        """
        SELECT c.*,
               cu.name AS coach_name, cu.email AS coach_email,
               tu.name AS assigned_trainer_name, tu.email AS assigned_trainer_email,
               t.current_workload AS trainer_current_workload
        FROM public.cohort c
        JOIN public.users cu ON cu.user_id = c.coach_user_id
        LEFT JOIN public.trainer t ON t.trainer_id = c.assigned_trainer_id
        LEFT JOIN public.users tu ON tu.user_id = t.user_id
        WHERE c.cohort_id = %s
        {lock_clause}
        """
    ).format(lock_clause=lock_clause)
    async with conn.cursor() as cur:
        await cur.execute(stmt, (cohort_id,))
        row = await cur.fetchone()
        return dict(row) if row else None


async def get_cohort_by_code(conn: AsyncConnection[Any], cohort_code: str) -> dict[str, Any] | None:
    async with conn.cursor() as cur:
        await cur.execute(
            "SELECT * FROM public.cohort WHERE LOWER(cohort_code) = LOWER(%s) LIMIT 1",
            (cohort_code.strip(),),
        )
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
    coach_user_id: int,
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
            WHERE cohort_id = %s AND version = %s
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
            WHERE cohort_id = %s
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
        sql = """
            UPDATE public.cohort
            SET assigned_trainer_id = NULL,
                allocation_score = NULL,
                allocation_explanation = %s,
                status = %s,
                updated_date = NOW(),
                updated_by = %s,
                version = version + 1
            WHERE cohort_id = %s AND version = %s
            RETURNING *
        """
        params: tuple[Any, ...] = (explanation, status, updated_by, cohort_id, expected_version)
    else:
        sql = """
            UPDATE public.cohort
            SET status = %s,
                updated_date = NOW(),
                updated_by = %s,
                version = version + 1
            WHERE cohort_id = %s AND version = %s
            RETURNING *
        """
        params = (status, updated_by, cohort_id, expected_version)

    async with conn.cursor() as cur:
        await cur.execute(sql, params)
        return await cur.fetchone()


async def delete_cohort_row(conn: AsyncConnection[Any], cohort_id: int) -> bool:
    async with conn.cursor() as cur:
        await cur.execute("DELETE FROM public.cohort WHERE cohort_id = %s RETURNING cohort_id", (cohort_id,))
        row = await cur.fetchone()
        return row is not None

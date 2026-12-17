"""Trainer repository with deterministic ascending lock ordering."""

from __future__ import annotations

from datetime import date
from typing import Any

from psycopg import AsyncConnection, sql

from app.auth.models import CallerContext, Role


async def list_all_trainers(conn: AsyncConnection[dict[str, Any]]) -> list[dict[str, Any]]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT t.*, u.name, u.email
            FROM public.trainer t
            JOIN public.users u ON u.user_id = t.user_id
            ORDER BY t.trainer_id ASC
            """
        )
        return [dict(r) for r in await cur.fetchall()]


async def search_trainers_scoped(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    *,
    query: str | None = None,
    skill: str | None = None,
    only_available: bool = False,
    limit: int = 20,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """Search trainers enforcing Section 6.2 role scope."""
    clauses: list[sql.SQL] = []
    params: list[Any] = []

    if caller.role == Role.TRAINER:
        clauses.append(sql.SQL("t.trainer_id = %s"))
        params.append(caller.trainer_id or -1)
    elif caller.role == Role.COACH:
        clauses.append(
            sql.SQL(
                """(
                EXISTS (
                    SELECT 1 FROM public.cohort c
                    WHERE c.coach_user_id = %s AND c.assigned_trainer_id = t.trainer_id
                )
                OR EXISTS (
                    SELECT 1 FROM public.cohort c2
                    WHERE c2.coach_user_id = %s AND c2.status IN ('PENDING', 'UNASSIGNED', 'ASSIGNED')
                )
            )"""
            )
        )
        params.extend([caller.user_id, caller.user_id])

    if query:
        like = f"%{query.strip()}%"
        clauses.append(sql.SQL("(u.name ILIKE %s OR u.email ILIKE %s OR t.skill_set ILIKE %s)"))
        params.extend([like, like, like])
    if skill:
        clauses.append(sql.SQL("t.skill_set ILIKE %s"))
        params.append(f"%{skill.strip()}%")
    if only_available:
        clauses.append(sql.SQL("t.current_workload < t.max_workload AND t.available_till >= CURRENT_DATE"))

    where_sql = sql.SQL("WHERE ") + sql.SQL(" AND ").join(clauses) if clauses else sql.SQL("")
    params.extend([limit, offset])

    stmt = sql.SQL(
        """
        SELECT t.*, u.name, u.email
        FROM public.trainer t
        JOIN public.users u ON u.user_id = t.user_id
        {where_clause}
        ORDER BY t.trainer_id ASC
        LIMIT %s OFFSET %s
        """
    ).format(where_clause=where_sql)
    async with conn.cursor() as cur:
        await cur.execute(stmt, params)
        return [dict(r) for r in await cur.fetchall()]


async def get_trainer_by_id(
    conn: AsyncConnection[dict[str, Any]],
    trainer_id: int,
    *,
    for_update: bool = False,
) -> dict[str, Any] | None:
    lock_clause = sql.SQL("FOR UPDATE OF t") if for_update else sql.SQL("")
    stmt = sql.SQL(
        """
        SELECT t.*, u.name, u.email
        FROM public.trainer t
        JOIN public.users u ON u.user_id = t.user_id
        WHERE t.trainer_id = %s
        {lock_clause}
        """
    ).format(lock_clause=lock_clause)
    async with conn.cursor() as cur:
        await cur.execute(stmt, (trainer_id,))
        row = await cur.fetchone()
        return dict(row) if row else None


async def lock_trainers_ordered(
    conn: AsyncConnection[Any],
    trainer_ids: list[int],
) -> dict[int, dict[str, Any]]:
    """Lock multiple trainers in strict ascending trainer_id order to prevent deadlocks."""
    unique_ids = sorted({tid for tid in trainer_ids if tid is not None})
    if not unique_ids:
        return {}
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT t.*, u.name, u.email
            FROM public.trainer t
            JOIN public.users u ON u.user_id = t.user_id
            WHERE t.trainer_id = ANY(%s)
            ORDER BY t.trainer_id ASC
            FOR UPDATE OF t
            """,
            (unique_ids,),
        )
        rows = await cur.fetchall()
    return {int(r["trainer_id"]): r for r in rows}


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
            WHERE trainer_id = %s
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
            WHERE coach_user_id = %s AND assigned_trainer_id IS NOT NULL
            """,
            (coach_user_id,),
        )
        rows = await cur.fetchall()
        return {int(r["assigned_trainer_id"]) for r in rows}

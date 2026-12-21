"""Notification and live summary repository."""

from __future__ import annotations

from typing import Any

from psycopg import AsyncConnection, sql

from app.auth.models import CallerContext, Role


async def create_notification(
    conn: AsyncConnection[dict[str, Any]],
    *,
    cohort_id: int | None,
    receiver_user_id: int,
    notification_type: str,
    message: str,
) -> None:
    """Insert a notification without RETURNING so strict SELECT RLS on receiver_user_id stays intact."""
    async with conn.cursor() as cur:
        await cur.execute(
            """
            INSERT INTO public.notification (cohort_id, receiver_user_id, notification_type, message, is_read)
            VALUES (%s, %s, %s, %s, false)
            """,
            (cohort_id, receiver_user_id, notification_type[:50], message[:500]),
        )


async def delete_notifications_by_cohort(conn: AsyncConnection[Any], cohort_id: int) -> int:
    async with conn.cursor() as cur:
        await cur.execute(
            "DELETE FROM public.notification WHERE cohort_id = %s",
            (cohort_id,),
        )
        return cur.rowcount


async def count_notifications_for_cohort(conn: AsyncConnection[Any], cohort_id: int) -> int:
    async with conn.cursor() as cur:
        await cur.execute(
            "SELECT COUNT(*) AS cnt FROM public.notification WHERE cohort_id = %s",
            (cohort_id,),
        )
        row = await cur.fetchone()
        return int(row["cnt"]) if row else 0


async def get_unread_count(conn: AsyncConnection[Any], user_id: int) -> int:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT COUNT(*) AS cnt
            FROM public.notification
            WHERE receiver_user_id = %s AND is_read = false
            """,
            (user_id,),
        )
        row = await cur.fetchone()
        return int(row["cnt"]) if row else 0


async def list_notifications(
    conn: AsyncConnection[dict[str, Any]],
    user_id: int,
    *,
    unread_only: bool = False,
    limit: int = 30,
    offset: int = 0,
) -> list[dict[str, Any]]:
    unread_sql = sql.SQL("AND n.is_read = false") if unread_only else sql.SQL("")
    stmt = sql.SQL(
        """
        SELECT n.notification_id, n.cohort_id, n.receiver_user_id,
               n.notification_type, n.message, n.is_read, n.created_date,
               c.cohort_code
        FROM public.notification n
        LEFT JOIN public.cohort c ON c.cohort_id = n.cohort_id
        WHERE n.receiver_user_id = %s {unread_clause}
        ORDER BY n.created_date DESC, n.notification_id DESC
        LIMIT %s OFFSET %s
        """
    ).format(unread_clause=unread_sql)
    async with conn.cursor() as cur:
        await cur.execute(stmt, (user_id, limit, offset))
        return [dict(r) for r in await cur.fetchall()]


async def list_notifications_paginated(
    conn: AsyncConnection[dict[str, Any]],
    user_id: int,
    *,
    unread_only: bool = False,
    limit: int = 20,
    before_id: int | None = None,
) -> tuple[list[dict[str, Any]], int | None, bool]:
    clauses: list[sql.Composable] = [sql.SQL("n.receiver_user_id = %s")]
    params: list[Any] = [user_id]
    if unread_only:
        clauses.append(sql.SQL("n.is_read = false"))
    if before_id is not None:
        clauses.append(sql.SQL("n.notification_id < %s"))
        params.append(before_id)
    params.append(limit + 1)

    stmt = sql.SQL(
        """
        SELECT n.notification_id, n.cohort_id, n.receiver_user_id,
               n.notification_type, n.message, n.is_read, n.created_date,
               c.cohort_code
        FROM public.notification n
        LEFT JOIN public.cohort c ON c.cohort_id = n.cohort_id
        WHERE {where_clause}
        ORDER BY n.notification_id DESC
        LIMIT %s
        """
    ).format(where_clause=sql.SQL(" AND ").join(clauses))
    async with conn.cursor() as cur:
        await cur.execute(stmt, params)
        rows = [dict(r) for r in await cur.fetchall()]
    has_more = len(rows) > limit
    items = rows[:limit]
    next_id = int(items[-1]["notification_id"]) if has_more and items else None
    return items, next_id, has_more


async def list_all_notifications_paginated(
    conn: AsyncConnection[dict[str, Any]],
    *,
    unread_only: bool = False,
    limit: int = 20,
    before_id: int | None = None,
) -> tuple[list[dict[str, Any]], int | None, bool]:
    """Admin-only paginated view across all users' notifications."""
    clauses: list[sql.Composable] = []
    params: list[Any] = []
    if unread_only:
        clauses.append(sql.SQL("n.is_read = false"))
    if before_id is not None:
        clauses.append(sql.SQL("n.notification_id < %s"))
        params.append(before_id)
    where_sql = sql.SQL("WHERE ") + sql.SQL(" AND ").join(clauses) if clauses else sql.SQL("")
    params.append(limit + 1)

    stmt = sql.SQL(
        """
        SELECT n.notification_id, n.cohort_id, n.receiver_user_id,
               n.notification_type, n.message, n.is_read, n.created_date,
               c.cohort_code, u.name AS receiver_name, u.email AS receiver_email
        FROM public.notification n
        LEFT JOIN public.cohort c ON c.cohort_id = n.cohort_id
        LEFT JOIN public.users u ON u.user_id = n.receiver_user_id
        {where_clause}
        ORDER BY n.notification_id DESC
        LIMIT %s
        """
    ).format(where_clause=where_sql)
    async with conn.cursor() as cur:
        await cur.execute(stmt, params)
        rows = [dict(r) for r in await cur.fetchall()]
    has_more = len(rows) > limit
    items = rows[:limit]
    next_id = int(items[-1]["notification_id"]) if has_more and items else None
    return items, next_id, has_more


async def delete_notification_by_id(conn: AsyncConnection[Any], notification_id: int) -> bool:
    async with conn.cursor() as cur:
        await cur.execute(
            "DELETE FROM public.notification WHERE notification_id = %s",
            (notification_id,),
        )
        return cur.rowcount > 0


async def mark_notifications_read(
    conn: AsyncConnection[dict[str, Any]],
    user_id: int,
    notification_ids: list[int] | None = None,
) -> int:
    async with conn.cursor() as cur:
        if notification_ids:
            await cur.execute(
                """
                UPDATE public.notification
                SET is_read = true
                WHERE receiver_user_id = %s
                  AND notification_id = ANY(%s)
                  AND is_read = false
                """,
                (user_id, notification_ids),
            )
        else:
            await cur.execute(
                """
                UPDATE public.notification
                SET is_read = true
                WHERE receiver_user_id = %s AND is_read = false
                """,
                (user_id,),
            )
        return cur.rowcount


async def get_dashboard_summary(conn: AsyncConnection[dict[str, Any]], caller: CallerContext) -> dict[str, Any]:
    """Role-scoped live cohort/trainer summary."""
    where_sql = sql.SQL("")
    params: list[Any] = []
    if caller.role == Role.COACH:
        where_sql = sql.SQL("WHERE deleted_at IS NULL AND coach_user_id = %s")
        params.append(caller.user_id)
    elif caller.role == Role.TRAINER:
        where_sql = sql.SQL("WHERE deleted_at IS NULL AND assigned_trainer_id = %s")
        params.append(caller.trainer_id or -1)
    else:
        where_sql = sql.SQL("WHERE deleted_at IS NULL")

    stmt = sql.SQL(
        """
        SELECT
            COUNT(*) AS total_cohorts,
            COUNT(*) FILTER (WHERE status = 'ASSIGNED') AS assigned_cohorts,
            COUNT(*) FILTER (WHERE status = 'UNASSIGNED') AS unassigned_cohorts,
            COUNT(*) FILTER (WHERE status = 'PENDING') AS pending_cohorts,
            COUNT(*) FILTER (WHERE status = 'ACTIVE') AS active_cohorts,
            COUNT(*) FILTER (WHERE status = 'COMPLETED') AS completed_cohorts,
            COUNT(*) FILTER (WHERE status = 'CANCELLED') AS cancelled_cohorts,
            COALESCE(SUM(trainee_count), 0) AS total_trainees
        FROM public.cohort
        {where_clause}
        """
    ).format(where_clause=where_sql)

    async with conn.cursor() as cur:
        await cur.execute(stmt, params)
        cohort_row = await cur.fetchone() or {}

        if caller.role == Role.TRAINER:
            await cur.execute(
                """
                SELECT COUNT(*) AS total_trainers,
                       COUNT(*) FILTER (
                           WHERE current_workload < max_workload AND available_till >= CURRENT_DATE
                       ) AS available_trainers,
                       COALESCE(SUM(current_workload), 0) AS current_workload,
                       COALESCE(SUM(max_workload), 0) AS max_workload
                FROM public.trainer
                WHERE trainer_id = %s AND deleted_at IS NULL
                """,
                (caller.trainer_id or -1,),
            )
        else:
            await cur.execute(
                """
                SELECT COUNT(*) AS total_trainers,
                       COUNT(*) FILTER (
                           WHERE current_workload < max_workload AND available_till >= CURRENT_DATE
                       ) AS available_trainers,
                       COALESCE(SUM(current_workload), 0) AS total_current_workload,
                       COALESCE(SUM(max_workload), 0) AS total_max_workload
                FROM public.trainer
                WHERE deleted_at IS NULL
                """
            )
        trainer_row = await cur.fetchone() or {}

    return {
        "scope": caller.role.value,
        "cohorts": dict(cohort_row),
        "trainers": dict(trainer_row),
    }


async def get_allocation_summary(conn: AsyncConnection[dict[str, Any]], caller: CallerContext) -> dict[str, Any]:
    """Role-scoped allocation type and score metrics."""
    where_sql = sql.SQL("")
    params: list[Any] = []
    if caller.role == Role.COACH:
        where_sql = sql.SQL("WHERE deleted_at IS NULL AND coach_user_id = %s")
        params.append(caller.user_id)
    elif caller.role == Role.TRAINER:
        where_sql = sql.SQL("WHERE deleted_at IS NULL AND assigned_trainer_id = %s")
        params.append(caller.trainer_id or -1)
    else:
        where_sql = sql.SQL("WHERE deleted_at IS NULL")

    stmt = sql.SQL(
        """
        SELECT
            COUNT(*) FILTER (WHERE assigned_trainer_id IS NOT NULL) AS assigned_count,
            COUNT(*) FILTER (WHERE status = 'UNASSIGNED') AS unassigned_count,
            COUNT(*) FILTER (WHERE allocation_type = 'AUTOMATIC') AS automatic_count,
            COUNT(*) FILTER (WHERE allocation_type IN ('ADMIN_OVERRIDE', 'MANUAL_OVERRIDE')) AS override_count,
            ROUND(AVG(allocation_score)::numeric, 2) AS average_score
        FROM public.cohort
        {where_clause}
        """
    ).format(where_clause=where_sql)

    async with conn.cursor() as cur:
        await cur.execute(stmt, params)
        row = await cur.fetchone() or {}
    return {
        "scope": caller.role.value,
        **{k: float(v) if k == "average_score" and v is not None else v for k, v in row.items()},
    }

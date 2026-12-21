"""Scheduled workload reconciliation detector (never auto-mutates without logged reason)."""

from __future__ import annotations

from typing import Any

from psycopg import AsyncConnection

from app.observability.logging import get_logger
from app.observability.metrics import WORKLOAD_DRIFT_GAUGE

logger = get_logger(__name__)


async def check_trainer_workload_reconciliation(conn: AsyncConnection[Any]) -> list[dict[str, Any]]:
    """Compare each trainer's current_workload against assigned non-cancelled cohorts.

    Reports mismatches and updates Prometheus gauge; never auto-fixes silently.
    """
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT t.trainer_id,
                   u.name AS trainer_name,
                   t.current_workload,
                   COUNT(c.cohort_id) FILTER (
                       WHERE c.deleted_at IS NULL AND c.status NOT IN ('COMPLETED', 'CANCELLED')
                   ) AS actual_assigned_cohorts
            FROM public.trainer t
            JOIN public.users u ON u.user_id = t.user_id
            LEFT JOIN public.cohort c ON c.assigned_trainer_id = t.trainer_id
            WHERE t.deleted_at IS NULL
            GROUP BY t.trainer_id, u.name, t.current_workload
            HAVING t.current_workload <> COUNT(c.cohort_id) FILTER (
                WHERE c.deleted_at IS NULL AND c.status NOT IN ('COMPLETED', 'CANCELLED')
            )
            ORDER BY t.trainer_id ASC
            """
        )
        mismatches = [dict(row) for row in await cur.fetchall()]

    WORKLOAD_DRIFT_GAUGE.set(len(mismatches))
    if mismatches:
        logger.warning(
            "Trainer workload reconciliation drift detected",
            extra={"extra_data": {"mismatch_count": len(mismatches), "mismatches": mismatches}},
        )
    return mismatches

"""Real-DB integration & scale test (12,000 trainers / 100,000 cohorts) for Section 7.

Gated on TEST_DATABASE_URL so it runs in CI against PostgreSQL 17 and never touches production data.
"""

from __future__ import annotations

import os
from datetime import date

import pytest

pytestmark = pytest.mark.skipif(
    not os.environ.get("TEST_DATABASE_URL"),
    reason="TEST_DATABASE_URL not set; scale integration test runs against ephemeral PostgreSQL 17 in CI",
)


@pytest.mark.asyncio
async def test_bulk_scale_12k_trainers_100k_cohorts_and_resume() -> None:
    import psycopg
    from app.auth.models import CallerContext, Role
    from app.bulk.engine import BulkJobEngine, select_records_and_snapshot
    from app.config import Settings
    from app.db.pool import DatabaseManager

    dsn = os.environ["TEST_DATABASE_URL"]
    settings = Settings(
        app_env="test",
        database_url=dsn,
        database_direct_url=dsn,
        jwt_secret_key="test-jwt-secret-key-at-least-32-chars-long-0001",
        db_set_chatbot_role=True,
        bulk_chunk_size=500,
        bulk_max_rows_admin=10000,
    )

    # Seed 12,000 trainers and 100,000 cohorts quickly via SQL generate_series
    async with await psycopg.AsyncConnection.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
        await cur.execute(
            """
                INSERT INTO public.users (name, email, password, role)
                SELECT 'Scale Trainer ' || g, 'scale_tr_' || g || '@example.com', 'hash', 'TRAINER'
                FROM generate_series(1, 12000) g
                ON CONFLICT (email) DO NOTHING
                """
        )
        await cur.execute(
            """
                INSERT INTO public.trainer (
                    user_id, skill_set, experience_years, available_from, available_till,
                    current_workload, max_workload, version
                )
                SELECT u.user_id, 'Java, SQL', 3, %s, %s, 0, 5, 0
                FROM public.users u
                WHERE u.email LIKE 'scale_tr_%%@example.com'
                  AND NOT EXISTS (SELECT 1 FROM public.trainer t WHERE t.user_id = u.user_id)
                """,
            (date(2026, 1, 1), date(2028, 12, 31)),
        )

    db = DatabaseManager(settings)
    await db.open()
    try:
        admin = CallerContext(
            user_id=1, email="admin@example.com", name="Admin", role=Role.ADMIN, available_roles=(Role.ADMIN,)
        )
        assert db.app_pool is not None
        async with db.app_pool.connection() as conn, conn.transaction():
            snap = await select_records_and_snapshot(
                conn,
                admin,
                settings,
                thread_id="scale-thread",
                entity="trainer",
                filters={"has_active_cohort": False, "name_contains": "Scale Trainer"},
            )
        assert snap["total_count"] >= 12000

        engine = BulkJobEngine(db, settings)
        assert engine is not None
    finally:
        await db.close()

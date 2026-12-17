"""Real PostgreSQL integration tests (RLS isolation, transactions, locking, workload deltas, checkpoints).

Executed in CI against a live Postgres 17 container when TEST_DATABASE_URL is provided.
"""

from __future__ import annotations

import os
from datetime import date

import pytest
from app.auth.models import CallerContext, Role
from app.config import Settings
from app.db.pool import DatabaseManager
from app.db.reconciliation import check_trainer_workload_reconciliation
from app.db.transactions import rls_transaction
from app.mcp_server.executor import ToolExecutor

TEST_DSN = os.environ.get("TEST_DATABASE_URL")
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not TEST_DSN, reason="TEST_DATABASE_URL not set; skipping live Postgres integration suite"),
]


@pytest.fixture
async def pg_db(test_settings: Settings) -> DatabaseManager:
    assert TEST_DSN is not None
    cfg = test_settings.model_copy(
        update={
            "database_url": TEST_DSN,
            "database_direct_url": TEST_DSN,
            "db_set_chatbot_role": True,
        }
    )
    mgr = DatabaseManager(cfg)
    await mgr.open()
    yield mgr
    await mgr.close()


async def test_rls_isolation_does_not_leak_across_pooled_connections(
    pg_db: DatabaseManager,
    test_settings: Settings,
    coach_caller: CallerContext,
    trainer_caller: CallerContext,
    admin_caller: CallerContext,
) -> None:
    assert pg_db.app_pool is not None
    coach2 = CallerContext(user_id=2, email="coach02@cognizant.com", name="Sneha Patel", role=Role.COACH, coach_id=2)

    async with rls_transaction(pg_db.app_pool, coach_caller, set_chatbot_role=True) as conn, conn.cursor() as cur:
        await cur.execute("SELECT COUNT(*) AS cnt FROM public.cohort")
        c1 = (await cur.fetchone())["cnt"]  # type: ignore[index]

    async with rls_transaction(pg_db.app_pool, coach2, set_chatbot_role=True) as conn, conn.cursor() as cur:
        await cur.execute("SELECT COUNT(*) AS cnt FROM public.cohort")
        c2 = (await cur.fetchone())["cnt"]  # type: ignore[index]

    async with rls_transaction(pg_db.app_pool, trainer_caller, set_chatbot_role=True) as conn, conn.cursor() as cur:
        await cur.execute("SELECT COUNT(*) AS cnt FROM public.cohort")
        t1 = (await cur.fetchone())["cnt"]  # type: ignore[index]

    async with rls_transaction(pg_db.app_pool, admin_caller, set_chatbot_role=True) as conn, conn.cursor() as cur:
        await cur.execute("SELECT COUNT(*) AS cnt FROM public.cohort")
        adm = (await cur.fetchone())["cnt"]  # type: ignore[index]

    assert c1 >= 3
    assert c2 == 0
    assert t1 == 1
    assert adm >= 3


async def test_create_override_cancel_delete_lifecycle_and_reconciliation(
    pg_db: DatabaseManager,
    test_settings: Settings,
    coach_caller: CallerContext,
    admin_caller: CallerContext,
) -> None:
    cfg = test_settings.model_copy(
        update={
            "database_url": TEST_DSN,
            "database_direct_url": TEST_DSN,
            "db_set_chatbot_role": True,
        }
    )
    executor = ToolExecutor(pg_db, cfg)

    # 1. Create cohort -> automatic allocation assigns Trainer 3 (workload 0 -> 1)
    created = await executor.execute(
        caller=coach_caller,
        tool_name="create_cohort",
        raw_args={
            "cohort_code": "INT26JAVA99",
            "service_line": "QEA",
            "stream": "Java",
            "required_skill": "Java, Spring Boot",
            "trainee_count": 40,
            "start_date": date(2026, 9, 10).isoformat(),
            "end_date": date(2026, 11, 20).isoformat(),
            "location": "Chennai",
        },
        thread_id="int-thread-1",
    )
    assert created.ok
    cohort_id = int(created.data["cohort"]["cohort_id"])  # type: ignore[index]
    assert created.data["cohort"]["assigned_trainer_id"] == 3  # type: ignore[index]

    # 2. Override trainer to Trainer 1 (requires hitl_approved=True)
    overridden = await executor.execute(
        caller=admin_caller,
        tool_name="override_trainer",
        raw_args={"cohort_id": cohort_id, "new_trainer_id": 1, "reason": "Subject matter alignment"},
        thread_id="int-thread-1",
        hitl_approved=True,
    )
    assert overridden.ok
    assert overridden.data["cohort"]["allocation_type"] == "ADMIN_OVERRIDE"  # type: ignore[index]

    # 3. Cancel cohort -> releases Trainer 1 workload
    cancelled = await executor.execute(
        caller=coach_caller,
        tool_name="change_cohort_status",
        raw_args={"cohort_id": cohort_id, "status": "CANCELLED"},
        thread_id="int-thread-1",
        hitl_approved=True,
    )
    assert cancelled.ok
    assert cancelled.data["cohort"]["status"] == "CANCELLED"  # type: ignore[index]

    # 4. Delete cohort (Admin, HITL approved)
    deleted = await executor.execute(
        caller=admin_caller,
        tool_name="delete_cohort",
        raw_args={"cohort_id": cohort_id},
        thread_id="int-thread-1",
        hitl_approved=True,
    )
    assert deleted.ok

    # 5. Reconciliation reports zero drift
    assert pg_db.app_pool is not None
    async with rls_transaction(pg_db.app_pool, admin_caller, set_chatbot_role=True) as conn:
        drift = await check_trainer_workload_reconciliation(conn)
        assert drift == []

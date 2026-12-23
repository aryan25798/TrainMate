"""Unit tests exercising all 23 MCP tool handlers, ToolExecutor HITL, and REST routers."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import date, datetime
from typing import Any

import pytest
from app.auth.jwt_service import create_access_token
from app.auth.models import CallerContext, Role
from app.auth.passwords import hash_password
from app.config import Settings
from app.guardrail.hitl import build_hitl_proposal
from app.main import create_app
from app.mcp_server import (
    allocation_tools,
    cohort_tools,
    email_tools,
    notification_report_tools,
    trainer_tools,
)
from app.mcp_server.executor import ToolExecutor
from app.mcp_server.schemas import (
    ChangeCohortStatusInput,
    CheckDuplicateCohortInput,
    CheckTrainerEligibilityInput,
    CreateCohortInput,
    DeleteCohortInput,
    ExplainAllocationInput,
    GetAllocationSummaryInput,
    GetCohortInput,
    GetDashboardSummaryInput,
    GetTrainerCapacityInput,
    GetUnreadCountInput,
    ListNotificationsInput,
    ListUnprocessedEmailsInput,
    MarkNotificationsReadInput,
    OverrideTrainerInput,
    ReallocateCohortInput,
    RecordSyncOutcomeInput,
    SearchCohortsInput,
    SearchTrainersInput,
    SendSimulatedEmailInput,
    SetTrainerAvailabilityInput,
    ToolErrorCode,
    UpdateCohortInput,
)
from httpx import ASGITransport, AsyncClient


class _DummyConn:
    """Minimal dummy connection passed to monkeypatched repo functions."""


@pytest.mark.unit
async def test_cohort_allocation_trainer_email_notification_tools(
    admin_caller: CallerContext,
    coach_caller: CallerContext,
    trainer_caller: CallerContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn = _DummyConn()
    sample_cohort = {
        "cohort_id": 1,
        "cohort_code": "QEA26SD001",
        "service_line": "QEA",
        "stream": "Java",
        "required_skill": "Java, Spring Boot",
        "trainee_count": 40,
        "start_date": date(2026, 9, 1),
        "end_date": date(2026, 11, 30),
        "location": "Chennai",
        "vertical": "General",
        "coach_user_id": 1,
        "assigned_trainer_id": 1,
        "assigned_trainer_name": "Rahul Kumar",
        "trainer_current_workload": 1,
        "status": "ASSIGNED",
        "version": 0,
        "allocation_score": 85.0,
        "allocation_explanation": "Matched",
        "allocation_type": "AUTOMATIC",
    }
    sample_trainer_1 = {
        "trainer_id": 1,
        "user_id": 3,
        "name": "Rahul Kumar",
        "email": "trainer01@cognizant.com",
        "skill_set": "Java, Spring Boot, SQL",
        "experience_years": 5.0,
        "available_from": date(2026, 8, 1),
        "available_till": date(2026, 12, 31),
        "current_workload": 1,
        "max_workload": 5,
    }
    sample_trainer_3 = {
        "trainer_id": 3,
        "user_id": 5,
        "name": "Amit Verma",
        "email": "trainer03@cognizant.com",
        "skill_set": "Java, Spring Boot, Microservices",
        "experience_years": 7.0,
        "available_from": date(2026, 8, 1),
        "available_till": date(2026, 12, 31),
        "current_workload": 0,
        "max_workload": 5,
    }

    async def _search_cohorts(*a: Any, **k: Any) -> list[dict[str, Any]]:
        return [sample_cohort]

    async def _get_cohort(_c: Any, cid: int, **k: Any) -> dict[str, Any] | None:
        return dict(sample_cohort) if cid == 1 else None

    async def _get_by_code(_c: Any, code: str) -> dict[str, Any] | None:
        return dict(sample_cohort) if code == "QEA26SD001" else None

    async def _insert_cohort(*a: Any, **k: Any) -> dict[str, Any]:
        return {**sample_cohort, "cohort_id": 1, "assigned_trainer_id": None, "status": "PENDING"}

    async def _list_trainers(*a: Any, **k: Any) -> list[dict[str, Any]]:
        return [dict(sample_trainer_1), dict(sample_trainer_3)]

    async def _get_trainer(_c: Any, tid: int, **k: Any) -> dict[str, Any] | None:
        return {1: dict(sample_trainer_1), 3: dict(sample_trainer_3)}.get(tid)

    async def _lock_trainers(_c: Any, tids: list[int]) -> dict[int, dict[str, Any]]:
        return {tid: {1: dict(sample_trainer_1), 3: dict(sample_trainer_3)}[tid] for tid in tids if tid in {1, 3}}

    async def _zero(*a: Any, **k: Any) -> int:
        return 0

    async def _zero_map(*a: Any, **k: Any) -> dict[int, int]:
        return {}

    async def _update_alloc(_c: Any, cid: int, **k: Any) -> dict[str, Any]:
        return {**sample_cohort, **k}

    async def _update_fields(_c: Any, cid: int, ver: int, **k: Any) -> dict[str, Any]:
        return {**sample_cohort, **k, "version": ver + 1}

    async def _update_status(_c: Any, cid: int, ver: int, **k: Any) -> dict[str, Any]:
        return {**sample_cohort, **k, "version": ver + 1}

    async def _create_notif(*a: Any, **k: Any) -> dict[str, Any]:
        return {"notification_id": 1}

    async def _adj_workload(*a: Any, **k: Any) -> dict[str, Any]:
        return dict(sample_trainer_1)

    async def _upd_avail(*a: Any, **k: Any) -> dict[str, Any]:
        return dict(sample_trainer_1)

    async def _del_notifs(*a: Any, **k: Any) -> int:
        return 2

    async def _del_cohort(*a: Any, **k: Any) -> bool:
        return True

    monkeypatch.setattr("app.db.cohort_repo.search_cohorts", _search_cohorts)
    monkeypatch.setattr("app.db.cohort_repo.get_cohort_by_id", _get_cohort)
    monkeypatch.setattr("app.db.cohort_repo.get_cohort_by_code", _get_by_code)
    monkeypatch.setattr("app.db.cohort_repo.insert_cohort", _insert_cohort)
    monkeypatch.setattr("app.db.cohort_repo.update_cohort_allocation", _update_alloc)
    monkeypatch.setattr("app.db.cohort_repo.update_cohort_fields", _update_fields)
    monkeypatch.setattr("app.db.cohort_repo.update_cohort_status_only", _update_status)
    monkeypatch.setattr("app.db.cohort_repo.count_completed_cohorts_before", _zero)
    monkeypatch.setattr("app.db.cohort_repo.count_completed_cohorts_for_trainers_before", _zero_map)
    monkeypatch.setattr("app.db.cohort_repo.delete_cohort_row", _del_cohort)
    monkeypatch.setattr("app.db.trainer_repo.list_all_trainers", _list_trainers)
    monkeypatch.setattr("app.db.trainer_repo.search_trainers_scoped", _list_trainers)
    monkeypatch.setattr("app.db.trainer_repo.get_trainer_by_id", _get_trainer)
    monkeypatch.setattr("app.db.trainer_repo.lock_trainers_ordered", _lock_trainers)
    monkeypatch.setattr("app.db.trainer_repo.adjust_trainer_workload", _adj_workload)
    monkeypatch.setattr("app.db.trainer_repo.update_trainer_availability", _upd_avail)
    monkeypatch.setattr("app.db.trainer_repo.coach_relevant_trainer_ids", lambda *a, **k: _async_set({1}))
    monkeypatch.setattr("app.db.trainer_repo.count_trainers_filtered", lambda *a, **k: _async_val(3))
    monkeypatch.setattr("app.db.trainer_repo.recompute_trainer_workloads", lambda *a, **k: _async_val({}))
    monkeypatch.setattr("app.db.cohort_repo.count_cohorts_filtered", lambda *a, **k: _async_val(1))
    monkeypatch.setattr(
        "app.db.cohort_repo.soft_delete_cohort_row", lambda *a, **k: _async_val({"cohort_id": 1, "deleted_at": None})
    )
    monkeypatch.setattr("app.db.snapshot_repo.compute_trainer_data_quality", lambda *a, **k: _async_val({}))
    monkeypatch.setattr("app.db.notification_repo.create_notification", _create_notif)
    monkeypatch.setattr("app.db.notification_repo.delete_notifications_by_cohort", _del_notifs)

    # Cohort tools
    r_sc = await cohort_tools.tool_search_cohorts(conn, coach_caller, SearchCohortsInput())  # type: ignore[arg-type]
    assert r_sc.ok and r_sc.data["count"] == 1  # type: ignore[index]

    r_gc = await cohort_tools.tool_get_cohort(conn, coach_caller, GetCohortInput(cohort_code="QEA26SD001"))  # type: ignore[arg-type]
    assert r_gc.ok

    r_cc = await cohort_tools.tool_create_cohort(
        conn,  # type: ignore[arg-type]
        coach_caller,
        CreateCohortInput(
            cohort_code="NEW26C01",
            service_line="QEA",
            stream="Java",
            required_skill="Java, Spring Boot",
            trainee_count=30,
            start_date=date(2026, 9, 1),
            end_date=date(2026, 11, 1),
            location="Chennai",
        ),
    )
    assert r_cc.ok

    r_uc = await cohort_tools.tool_update_cohort(
        conn,  # type: ignore[arg-type]
        coach_caller,
        UpdateCohortInput(cohort_id=1, expected_version=0, required_skill="Python"),
    )
    assert r_uc.ok

    # Status tool rejects PENDING, allows ACTIVE & CANCELLED
    r_bad_status = await cohort_tools.tool_change_cohort_status(
        conn,
        coach_caller,
        ChangeCohortStatusInput(cohort_id=1, status="PENDING"),  # type: ignore[arg-type]
    )
    assert not r_bad_status.ok and r_bad_status.error.code == ToolErrorCode.VALIDATION_ERROR  # type: ignore[union-attr]

    r_act = await cohort_tools.tool_change_cohort_status(
        conn,
        coach_caller,
        ChangeCohortStatusInput(cohort_id=1, status="active"),  # type: ignore[arg-type]
    )
    assert r_act.ok

    r_can = await cohort_tools.tool_change_cohort_status(
        conn,
        coach_caller,
        ChangeCohortStatusInput(cohort_id=1, status="CANCELLED"),  # type: ignore[arg-type]
    )
    assert r_can.ok

    r_del = await cohort_tools.tool_delete_cohort(
        conn,
        admin_caller,
        DeleteCohortInput(cohort_id=1),  # type: ignore[arg-type]
    )
    assert r_del.ok

    # Allocation tools
    r_exp = await allocation_tools.tool_explain_allocation(
        conn,
        coach_caller,
        ExplainAllocationInput(cohort_id=1),  # type: ignore[arg-type]
    )
    assert r_exp.ok and len(r_exp.data["eligible_candidates"]) == 2  # type: ignore[index]

    r_real = await allocation_tools.tool_reallocate_cohort(
        conn,
        coach_caller,
        ReallocateCohortInput(cohort_id=1),  # type: ignore[arg-type]
    )
    assert r_real.ok

    r_ovr = await allocation_tools.tool_override_trainer(
        conn,  # type: ignore[arg-type]
        admin_caller,
        OverrideTrainerInput(cohort_id=1, new_trainer_id=3, reason="Expert needed"),
    )
    assert r_ovr.ok

    # Trainer tools
    r_st = await trainer_tools.tool_search_trainers(conn, admin_caller, SearchTrainersInput())  # type: ignore[arg-type]
    assert r_st.ok
    r_cap = await trainer_tools.tool_get_trainer_capacity(conn, trainer_caller, GetTrainerCapacityInput())  # type: ignore[arg-type]
    assert r_cap.ok
    r_el = await trainer_tools.tool_check_trainer_eligibility(
        conn,
        coach_caller,
        CheckTrainerEligibilityInput(trainer_id=3, cohort_id=1),  # type: ignore[arg-type]
    )
    assert r_el.ok
    r_av = await trainer_tools.tool_set_trainer_availability(
        conn,
        admin_caller,
        SetTrainerAvailabilityInput(trainer_id=1, available=True),  # type: ignore[arg-type]
    )
    assert r_av.ok

    # Email tools
    monkeypatch.setattr("app.db.email_repo.list_unprocessed_emails", lambda *a, **k: _async_val([]))
    monkeypatch.setattr(
        "app.db.email_repo.check_duplicate_cohort",
        lambda *a, **k: _async_val({"is_duplicate": False, "reason": None, "match": None}),
    )
    monkeypatch.setattr("app.db.email_repo.insert_sync_log", lambda *a, **k: _async_val({"sync_log_id": 1}))
    monkeypatch.setattr("app.db.email_repo.insert_simulated_email", lambda *a, **k: _async_val({"email_id": 1}))
    monkeypatch.setattr("app.db.user_repo.get_user_by_id", lambda *a, **k: _async_val({"user_id": 1, "role": "COACH"}))
    monkeypatch.setattr("app.db.user_repo.get_user_roles", lambda *a, **k: _async_val((Role.COACH,)))

    r_em1 = await email_tools.tool_list_unprocessed_emails(
        conn,
        coach_caller,
        ListUnprocessedEmailsInput(),  # type: ignore[arg-type]
    )
    assert r_em1.ok
    r_em2 = await email_tools.tool_check_duplicate_cohort(
        conn,
        coach_caller,
        CheckDuplicateCohortInput(cohort_code="X"),  # type: ignore[arg-type]
    )
    assert r_em2.ok
    r_em3 = await email_tools.tool_record_sync_outcome(
        conn,
        coach_caller,
        RecordSyncOutcomeInput(email_id=1, outcome="SKIPPED_DUPLICATE"),  # type: ignore[arg-type]
    )
    assert r_em3.ok
    r_em4 = await email_tools.tool_send_simulated_email(
        conn,
        admin_caller,
        SendSimulatedEmailInput(recipient_coach_user_id=1, subject="Cohort", body="Body text here"),  # type: ignore[arg-type]
    )
    assert r_em4.ok

    # Notification & report tools
    monkeypatch.setattr("app.db.notification_repo.get_unread_count", lambda *a, **k: _async_val(4))
    monkeypatch.setattr(
        "app.db.notification_repo.list_notifications", lambda *a, **k: _async_val([{"notification_id": 1}])
    )
    monkeypatch.setattr("app.db.notification_repo.mark_notifications_read", lambda *a, **k: _async_val(2))
    monkeypatch.setattr(
        "app.db.notification_repo.get_dashboard_summary", lambda *a, **k: _async_val({"scope": "COACH"})
    )
    monkeypatch.setattr(
        "app.db.notification_repo.get_allocation_summary", lambda *a, **k: _async_val({"scope": "COACH"})
    )

    r_n1 = await notification_report_tools.tool_get_unread_count(
        conn,
        coach_caller,
        GetUnreadCountInput(),  # type: ignore[arg-type]
    )
    assert r_n1.data == {"unread_count": 4}
    r_n2 = await notification_report_tools.tool_list_notifications(
        conn,
        coach_caller,
        ListNotificationsInput(),  # type: ignore[arg-type]
    )
    assert r_n2.ok
    r_n3 = await notification_report_tools.tool_mark_notifications_read(
        conn,
        coach_caller,
        MarkNotificationsReadInput(),  # type: ignore[arg-type]
    )
    assert r_n3.data == {"marked_read": 2}
    r_n4 = await notification_report_tools.tool_get_dashboard_summary(
        conn,
        coach_caller,
        GetDashboardSummaryInput(),  # type: ignore[arg-type]
    )
    assert r_n4.ok
    r_n5 = await notification_report_tools.tool_get_allocation_summary(
        conn,
        coach_caller,
        GetAllocationSummaryInput(),  # type: ignore[arg-type]
    )
    assert r_n5.ok


async def _async_val(val: Any) -> Any:
    return val


async def _async_set(val: set[int]) -> set[int]:
    return val


@pytest.mark.unit
async def test_tool_executor_hitl_pause_and_guardrail_denial(
    test_settings: Settings,
    coach_caller: CallerContext,
    trainer_caller: CallerContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    @asynccontextmanager
    async def _fake_tx(pool: Any, caller: Any, **kwargs: Any) -> Any:
        yield _DummyConn()

    monkeypatch.setattr("app.mcp_server.executor.rls_transaction", _fake_tx)
    monkeypatch.setattr("app.db.audit_repo.append_audit_log", lambda *a, **k: _async_val(1))
    monkeypatch.setattr(
        "app.db.cohort_repo.get_cohort_by_id",
        lambda *a, **k: _async_val(
            {
                "cohort_id": 1,
                "cohort_code": "QEA26SD001",
                "coach_user_id": 1,
                "assigned_trainer_name": "Rahul",
                "trainer_current_workload": 2,
            }
        ),
    )
    monkeypatch.setattr("app.db.notification_repo.count_notifications_for_cohort", lambda *a, **k: _async_val(3))
    monkeypatch.setattr(
        "app.db.hitl_repo.create_hitl_request",
        lambda *a, **k: _async_val({"hitl_id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"}),
    )
    monkeypatch.setattr("app.db.hitl_repo.supersede_pending_hitls", lambda *a, **k: _async_val(0))

    fake_db = type("DB", (), {"app_pool": object()})()
    executor = ToolExecutor(fake_db, test_settings)  # type: ignore[arg-type]

    # Trainer denied by RBAC
    denied = await executor.execute(caller=trainer_caller, tool_name="delete_cohort", raw_args={"cohort_id": 1})
    assert not denied.ok and denied.error.code == ToolErrorCode.FORBIDDEN  # type: ignore[union-attr]

    # Coach cancelling own cohort pauses for HITL
    paused = await executor.execute(
        caller=coach_caller,
        tool_name="change_cohort_status",
        raw_args={"cohort_id": 1, "status": "CANCELLED"},
        thread_id="t-hitl",
    )
    assert not paused.ok
    assert paused.error is not None and paused.error.code == ToolErrorCode.CONFIRMATION_REQUIRED
    assert paused.data is not None and paused.data["hitl_request"]["destructive"] is True

    # Build proposals for override and availability too
    p_ovr = build_hitl_proposal("override_trainer", {"cohort_id": 1, "new_trainer_id": 3, "reason": "Backup"})
    assert "Backup" in p_ovr.consequence_summary
    p_av = build_hitl_proposal("set_trainer_availability", {"trainer_id": 1, "available": False})
    assert "available=False" in p_av.consequence_summary


@pytest.mark.unit
async def test_auth_login_switch_role_health_metrics_and_routers(
    test_settings: Settings,
    admin_caller: CallerContext,
    coach_caller: CallerContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    @asynccontextmanager
    async def _fake_tx(pool: Any, caller: Any, **kwargs: Any) -> Any:
        yield _DummyConn()

    pw_hash = hash_password("coach123", rounds=4)
    monkeypatch.setattr("app.api.routers.auth.rls_transaction", _fake_tx)
    monkeypatch.setattr("app.api.routers.notifications.rls_transaction", _fake_tx)
    monkeypatch.setattr("app.api.routers.emails.rls_transaction", _fake_tx)
    monkeypatch.setattr(
        "app.db.user_repo.find_users_by_identifier",
        lambda *a, **k: _async_val(
            [
                {
                    "user_id": 1,
                    "name": "Amit Sharma",
                    "email": "coach01@cognizant.com",
                    "password": pw_hash,
                    "role": "COACH",
                }
            ]
        ),
    )
    monkeypatch.setattr("app.db.user_repo.get_user_roles", lambda *a, **k: _async_val((Role.ADMIN, Role.COACH)))
    monkeypatch.setattr(
        "app.db.user_repo.get_user_by_id",
        lambda *a, **k: _async_val(
            {"user_id": 1, "name": "Amit Sharma", "email": "coach01@cognizant.com", "role": "COACH"}
        ),
    )
    monkeypatch.setattr("app.db.user_repo.store_refresh_token", lambda *a, **k: _async_val(None))
    monkeypatch.setattr("app.db.notification_repo.get_unread_count", lambda *a, **k: _async_val(2))
    monkeypatch.setattr("app.db.notification_repo.list_notifications", lambda *a, **k: _async_val([]))
    monkeypatch.setattr("app.db.notification_repo.mark_notifications_read", lambda *a, **k: _async_val(1))
    monkeypatch.setattr("app.db.email_repo.list_coach_inbox", lambda *a, **k: _async_val([]))
    monkeypatch.setattr(
        "app.db.user_repo.list_coach_users", lambda *a, **k: _async_val([{"user_id": 1, "name": "Amit"}])
    )

    app = create_app(test_settings)
    app.state.db = type(
        "DB",
        (),
        {"app_pool": object(), "health_check": staticmethod(lambda: _async_val(True))},
    )()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.get("/health")).status_code == 200
        assert (await client.get("/ready")).status_code == 503
        app.state.ready = True
        assert (await client.get("/ready")).status_code == 200
        assert (await client.get("/metrics")).status_code == 200

        # Login succeeds with valid password and fails uniformly with bad password
        r_bad = await client.post("/api/auth/login", json={"identifier": "coach01", "password": "wrong"})
        assert r_bad.status_code == 401
        assert r_bad.json()["message"] == "Invalid login ID or password"

        r_login = await client.post("/api/auth/login", json={"identifier": "coach01", "password": "coach123"})
        assert r_login.status_code == 200
        tok = r_login.json()["access_token"]

        # Switch role to granted ADMIN role succeeds; ungranted TRAINER fails 403
        r_sw = await client.post(
            "/api/auth/switch-role",
            headers={"Authorization": f"Bearer {tok}"},
            json={"role": "ADMIN"},
        )
        assert r_sw.status_code == 200
        assert r_sw.json()["user"]["role"] == "ADMIN"

        r_sw_bad = await client.post(
            "/api/auth/switch-role",
            headers={"Authorization": f"Bearer {tok}"},
            json={"role": "TRAINER"},
        )
        assert r_sw_bad.status_code == 403

        # Notifications & Coach inbox
        assert (await client.get("/api/notifications/unread-count", headers={"Authorization": f"Bearer {tok}"})).json()[
            "unread_count"
        ] == 2
        assert (await client.get("/api/notifications", headers={"Authorization": f"Bearer {tok}"})).status_code == 200
        assert (
            await client.post("/api/notifications/mark-read", headers={"Authorization": f"Bearer {tok}"}, json={})
        ).status_code == 200
        assert (await client.get("/api/coach/emails", headers={"Authorization": f"Bearer {tok}"})).status_code == 200
        # Coach cannot call /api/admin/coaches
        assert (await client.get("/api/admin/coaches", headers={"Authorization": f"Bearer {tok}"})).status_code == 403
        adm_tok, _ = create_access_token(admin_caller, test_settings)
        assert (
            await client.get("/api/admin/coaches", headers={"Authorization": f"Bearer {adm_tok}"})
        ).status_code == 200
        _ = datetime.now()

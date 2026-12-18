"""Admin super-user matrix, Coach/Trainer denial matrix, and DB-level least-privilege tests (Section 9.1)."""

from __future__ import annotations

from datetime import date
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.auth.models import CallerContext, Role, normalize_role
from app.guardrail.policy import COACH_ONLY_TOOLS, ROLE_PERMISSIONS, TOOL_PERMISSIONS, check_tool_role
from app.mcp_server import allocation_tools, cohort_tools, user_tools
from app.mcp_server.registry import TOOL_REGISTRY
from app.mcp_server.schemas import DeleteUserInput, OverrideCohortStatusInput, OverrideTrainerInput, UpdateUserInput


def _caller(role: Role, *, user_id: int = 1, trainer_id: int | None = None) -> CallerContext:
    return CallerContext(
        user_id=user_id,
        email=f"{role.value.lower()}@cognizant.com",
        name=role.value.title(),
        role=role,
        available_roles=(role,),
        coach_id=user_id if role == Role.COACH else None,
        trainer_id=trainer_id,
    )


def test_role_normalization_variants_and_unknown_rejected() -> None:
    assert normalize_role("admin") == Role.ADMIN
    assert normalize_role("ROLE_ADMIN") == Role.ADMIN
    assert normalize_role("  coach ") == Role.COACH
    assert normalize_role("ROLE_TRAINER") == Role.TRAINER
    with pytest.raises(ValueError):
        normalize_role("SUPER_HACKER")


def test_unified_permission_map_covers_every_registered_tool() -> None:
    missing = set(TOOL_REGISTRY.keys()) - set(TOOL_PERMISSIONS.keys())
    assert missing == set(), f"Tools missing from TOOL_PERMISSIONS: {missing}"

    admin_allowed_tools = {
        name for name, perm in TOOL_PERMISSIONS.items() if perm in ROLE_PERMISSIONS[Role.ADMIN]
    }
    expected_admin_tools = set(TOOL_REGISTRY.keys()) - COACH_ONLY_TOOLS
    assert admin_allowed_tools == expected_admin_tools


@pytest.mark.parametrize(
    "admin_only_tool",
    [
        "delete_cohort",
        "delete_cohorts",
        "override_cohort_status",
        "override_trainer",
        "create_trainer",
        "update_trainers",
        "delete_trainer",
        "set_trainer_availability",
        "list_users",
        "create_user",
        "update_user",
        "delete_user",
        "reset_user_password",
        "create_notification",
        "delete_notification",
        "list_audit_logs",
        "send_simulated_email",
    ],
)
def test_admin_allowed_and_coach_trainer_denied_matrix(admin_only_tool: str) -> None:
    assert check_tool_role(_caller(Role.ADMIN, user_id=6), admin_only_tool).allowed is True
    assert check_tool_role(_caller(Role.COACH, user_id=1), admin_only_tool).allowed is False
    assert check_tool_role(_caller(Role.TRAINER, user_id=2, trainer_id=1), admin_only_tool).allowed is False


@pytest.mark.asyncio
async def test_admin_override_trainer_bypasses_eligibility_and_surfaces_warnings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    admin = _caller(Role.ADMIN, user_id=6)
    cohort_row: dict[str, Any] = {
        "cohort_id": 10,
        "cohort_code": "QEA26OV1",
        "service_line": "QEA",
        "stream": "Java",
        "required_skill": "Kubernetes, Terraform",
        "trainee_count": 30,
        "start_date": date(2026, 11, 1),
        "end_date": date(2026, 12, 15),
        "location": "Chennai",
        "coach_user_id": 1,
        "assigned_trainer_id": None,
        "status": "UNASSIGNED",
        "version": 0,
    }
    ineligible_trainer: dict[str, Any] = {
        "trainer_id": 2,
        "user_id": 3,
        "name": "Priya Nair",
        "email": "priya@cognizant.com",
        "skill_set": "Python, Django",
        "experience_years": 6.0,
        "available_from": date(2026, 1, 1),
        "available_till": date(2026, 10, 31),
        "current_workload": 5,
        "max_workload": 5,
        "version": 0,
    }

    monkeypatch.setattr(allocation_tools.cohort_repo, "get_cohort_by_id", AsyncMock(return_value=cohort_row))
    monkeypatch.setattr(
        allocation_tools.trainer_repo,
        "lock_trainers_ordered",
        AsyncMock(return_value={2: ineligible_trainer}),
    )
    monkeypatch.setattr(allocation_tools.cohort_repo, "count_completed_cohorts_before", AsyncMock(return_value=1))
    adj_mock = AsyncMock()
    monkeypatch.setattr(allocation_tools.trainer_repo, "adjust_trainer_workload", adj_mock)
    monkeypatch.setattr(
        allocation_tools.cohort_repo,
        "update_cohort_allocation",
        AsyncMock(return_value={**cohort_row, "assigned_trainer_id": 2, "status": "ASSIGNED"}),
    )
    monkeypatch.setattr(allocation_tools.notification_repo, "create_notification", AsyncMock())

    res = await allocation_tools.tool_override_trainer(
        MagicMock(),
        admin,
        OverrideTrainerInput(cohort_id=10, new_trainer_id=2, reason="Executive exception"),
    )
    assert res.ok is True
    assert res.data is not None
    warnings = res.data["warnings"]
    assert len(warnings) == 3
    assert any("skill" in w.lower() for w in warnings)
    assert any("availability" in w.lower() for w in warnings)
    assert any("capacity" in w.lower() for w in warnings)
    adj_mock.assert_awaited_once()


@pytest.mark.asyncio
async def test_admin_override_cohort_status_consistency_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    admin = _caller(Role.ADMIN, user_id=6)
    assigned_cohort: dict[str, Any] = {
        "cohort_id": 5,
        "cohort_code": "QEA26ST1",
        "coach_user_id": 1,
        "assigned_trainer_id": 2,
        "status": "ASSIGNED",
        "version": 1,
    }
    monkeypatch.setattr(cohort_tools.cohort_repo, "get_cohort_by_id", AsyncMock(return_value=assigned_cohort))
    monkeypatch.setattr(
        cohort_tools.trainer_repo, "get_trainer_by_id", AsyncMock(return_value={"trainer_id": 2, "name": "T2"})
    )
    adj_mock = AsyncMock()
    monkeypatch.setattr(cohort_tools.trainer_repo, "adjust_trainer_workload", adj_mock)
    upd_mock = AsyncMock(return_value={**assigned_cohort, "status": "UNASSIGNED", "assigned_trainer_id": None})
    monkeypatch.setattr(cohort_tools.cohort_repo, "update_cohort_status_only", upd_mock)

    res = await cohort_tools.tool_override_cohort_status(
        MagicMock(),
        admin,
        OverrideCohortStatusInput(cohort_id=5, status="UNASSIGNED", reason="Reopening slot"),
    )
    assert res.ok is True
    adj_mock.assert_awaited_once()
    assert upd_mock.await_args is not None
    assert upd_mock.await_args.kwargs["clear_trainer"] is True

    # Moving unassigned cohort to ASSIGNED without trainer_id must fail with clear message
    unassigned = {**assigned_cohort, "assigned_trainer_id": None, "status": "UNASSIGNED"}
    monkeypatch.setattr(cohort_tools.cohort_repo, "get_cohort_by_id", AsyncMock(return_value=unassigned))
    res_bad = await cohort_tools.tool_override_cohort_status(
        MagicMock(),
        admin,
        OverrideCohortStatusInput(cohort_id=5, status="ASSIGNED", reason="Force assign"),
    )
    assert res_bad.ok is False
    assert res_bad.error is not None
    assert "trainer_id" in res_bad.error.message


@pytest.mark.asyncio
async def test_admin_cannot_delete_or_demote_self_or_last_admin(monkeypatch: pytest.MonkeyPatch) -> None:
    admin = _caller(Role.ADMIN, user_id=6)
    monkeypatch.setattr(
        user_tools.user_repo,
        "get_user_by_id",
        AsyncMock(return_value={"user_id": 6, "email": "admin@cognizant.com", "role": "ADMIN"}),
    )
    monkeypatch.setattr(user_tools.user_repo, "count_admin_users", AsyncMock(return_value=1))

    res_del_self = await user_tools.tool_delete_user(MagicMock(), admin, DeleteUserInput(user_id=6))
    assert res_del_self.ok is False

    res_demote_self = await user_tools.tool_update_user(
        MagicMock(), admin, UpdateUserInput(user_id=6, role="COACH")
    )
    assert res_demote_self.ok is False

    # Other admin when only 1 admin exists cannot be demoted
    monkeypatch.setattr(
        user_tools.user_repo,
        "get_user_by_id",
        AsyncMock(return_value={"user_id": 99, "email": "otheradmin@cognizant.com", "role": "ADMIN"}),
    )
    res_demote_last = await user_tools.tool_update_user(
        MagicMock(), admin, UpdateUserInput(user_id=99, role="COACH")
    )
    assert res_demote_last.ok is False
    assert res_demote_last.error is not None
    assert "last remaining Admin" in res_demote_last.error.message


@pytest.mark.asyncio
async def test_live_db_least_privilege_roles_cannot_read_password_hashes() -> None:
    """Verify against PostgreSQL that chatbot_read & chatbot_write cannot SELECT users.password."""
    import psycopg
    from app.config import get_settings

    settings = get_settings()
    if "localhost" in settings.database_url:
        pytest.skip("No live Postgres/Supabase configured in pytest DATABASE_URL")

    async with await psycopg.AsyncConnection.connect(settings.database_url) as conn:
        for role_name in ("chatbot_read", "chatbot_write"):
            async with conn.transaction(), conn.cursor() as cur:
                await cur.execute(f"SET LOCAL ROLE {role_name}")
                await cur.execute("SELECT user_id, email, role FROM public.users LIMIT 1")
                row = await cur.fetchone()
                assert row is not None
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    await cur.execute("SELECT password FROM public.users LIMIT 1")

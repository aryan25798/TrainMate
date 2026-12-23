"""Unit tests covering Failures 1-17 and Section 9 contracts."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock

import pytest
from app.agents.guardrail_node import _summarize_tool_result
from app.api.routers.agent import _is_typed_confirmation
from app.auth.models import CallerContext, Role
from app.bulk.engine import BulkValidationError, build_bulk_proposal
from app.config import Settings
from app.guardrail.hitl import build_hitl_proposal
from app.guardrail.policy import check_bulk_permission, check_tool_role
from app.guardrail.target_guard import names_agree
from app.mcp_server.schemas import ToolErrorCode, ToolErrorModel, ToolExecutionResult


def _caller(role: Role, user_id: int = 1, trainer_id: int | None = None) -> CallerContext:
    return CallerContext(
        user_id=user_id,
        email=f"{role.value.lower()}@cognizant.com",
        name=role.value.title(),
        role=role,
        available_roles=[role],
        trainer_id=trainer_id,
    )


def test_single_permission_function_consistent_across_5_runs() -> None:
    admin = _caller(Role.ADMIN, user_id=6)
    coach = _caller(Role.COACH, user_id=1)
    trainer = _caller(Role.TRAINER, user_id=3, trainer_id=1)

    for _ in range(5):
        assert check_bulk_permission(admin, "trainer", "soft_delete").allowed is True
        coach_tr = check_bulk_permission(coach, "trainer", "soft_delete")
        assert coach_tr.allowed is False
        assert "permission" in coach_tr.reason.lower()

        coach_hd = check_bulk_permission(coach, "cohort", "hard_delete")
        assert coach_hd.allowed is False
        assert "cohort:delete" in coach_hd.reason

        tr_bulk = check_bulk_permission(trainer, "cohort", "update_cohorts")
        assert tr_bulk.allowed is False
        assert "bulk:select" in tr_bulk.reason

        tool_denial = check_tool_role(coach, "delete_trainer")
        assert tool_denial.allowed is False
        assert "trainer:delete" in tool_denial.reason


def test_name_agreement_blocks_ayush_to_aman() -> None:
    agrees, exact = names_agree("ayush", "Aman")
    assert agrees is False
    assert exact is False

    agrees2, exact2 = names_agree("Nihar", "Nihar")
    assert agrees2 is True
    assert exact2 is True

    agrees3, exact3 = names_agree("Priya Verma", "Priya Sharma")
    assert agrees3 is False
    assert exact3 is False


def test_hitl_pause_summarizes_as_waiting_not_failed() -> None:
    res = ToolExecutionResult(
        ok=False,
        tool_name="delete_trainer",
        error=ToolErrorModel(code=ToolErrorCode.CONFIRMATION_REQUIRED, message="Confirmation required"),
    )
    assert _summarize_tool_result(res) == "Waiting for your confirmation"


def test_typed_confirmation_detection() -> None:
    assert _is_typed_confirmation("yes") is True
    assert _is_typed_confirmation("Confirm.") is True
    assert _is_typed_confirmation("OK!") is True
    assert _is_typed_confirmation("Show active cohorts") is False
    assert _is_typed_confirmation("Delete trainer Nihar") is False


def test_delete_user_and_trainer_proposals_are_soft_delete_with_linked_metadata() -> None:
    tr_prop = build_hitl_proposal(
        "delete_trainer",
        {"trainer_id": 6, "requested_name": "Aman"},
        {"trainer_name": "Aman", "linked_user": {"user_id": 10, "email": "aman@example.com"}},
    )
    assert tr_prop.action_name == "Soft Delete Trainer"
    assert "permanently" not in tr_prop.consequence_summary.lower()
    assert tr_prop.metadata["linked_user"]["email"] == "aman@example.com"

    u_prop = build_hitl_proposal(
        "delete_user",
        {"user_id": 10},
        {"email": "aman@example.com", "linked_trainer": {"trainer_id": 6}},
    )
    assert u_prop.action_name == "Soft Delete User"
    assert "permanently" not in u_prop.consequence_summary.lower()
    assert u_prop.metadata["linked_trainer"]["trainer_id"] == 6


@pytest.mark.asyncio
async def test_bulk_stage_10_cohorts_and_blocks_hard_delete_in_chat(test_settings: Settings) -> None:
    admin = _caller(Role.ADMIN, user_id=6)
    conn: Any = AsyncMock()

    rows = [
        {
            "cohort_code": f"COH26-{i:03d}",
            "service_line": "QEA",
            "stream": "Java",
            "required_skill": "Java, SQL",
            "trainee_count": 30,
            "start_date": "2026-10-01",
            "end_date": "2026-12-31",
            "location": "Chennai",
        }
        for i in range(1, 11)
    ]
    proposal = await build_bulk_proposal(
        conn,
        admin,
        test_settings,
        {"operation": "create_cohorts", "entity": "cohort", "rows": rows},
    )
    assert proposal["total_count"] == 10
    assert proposal["metadata"]["valid_count"] == 10
    assert proposal["metadata"]["invalid_count"] == 0

    with pytest.raises(BulkValidationError) as exc:
        await build_bulk_proposal(
            conn,
            admin,
            test_settings,
            {"operation": "hard_delete", "entity": "trainer", "snapshot_id": "dummy"},
        )
    assert exc.value.code == "FORBIDDEN"


@pytest.mark.asyncio
async def test_bulk_stage_lists_invalid_rows_separately(test_settings: Settings) -> None:
    admin = _caller(Role.ADMIN, user_id=6)
    conn: Any = AsyncMock()
    rows = [
        {
            "cohort_code": "COH-OK-1",
            "service_line": "QEA",
            "stream": "Java",
            "required_skill": "Java",
            "trainee_count": 20,
            "start_date": "2026-10-01",
            "end_date": "2026-12-01",
            "location": "Pune",
        },
        {
            "cohort_code": "COH-BAD-2",
            "service_line": "QEA",
            "stream": "Java",
            "required_skill": "Java",
            "trainee_count": 20,
            "start_date": "2026-12-01",
            "end_date": "2026-10-01",
            "location": "Pune",
        },
    ]
    proposal = await build_bulk_proposal(
        conn,
        admin,
        test_settings,
        {"operation": "create_cohorts", "entity": "cohort", "rows": rows},
    )
    assert proposal["metadata"]["valid_count"] == 1
    assert proposal["metadata"]["invalid_count"] == 1
    assert proposal["metadata"]["invalid_rows"][0]["row_number"] == 2

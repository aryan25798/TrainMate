"""Tests for Section 11 (sequenced SSE replay) and Section 12 (cohort owner choice, user lifecycle, safe delete)."""

from __future__ import annotations

from datetime import date
from typing import Any
from unittest.mock import patch

import pytest
from app.agents.run_manager import ActiveChatRun
from app.auth.models import CallerContext, Role
from app.mcp_server import cohort_tools, user_tools
from app.mcp_server.schemas import (
    CreateCohortInput,
    CreateUserInput,
    DeleteUserInput,
    ResetUserPasswordInput,
    ToolErrorCode,
    UpdateUserInput,
)


class _DummyConn:
    pass


def _admin() -> CallerContext:
    return CallerContext(
        user_id=1, email="admin@example.com", name="Admin", role=Role.ADMIN, available_roles=(Role.ADMIN,)
    )


def _coach() -> CallerContext:
    return CallerContext(
        user_id=2,
        email="coach@example.com",
        name="Coach",
        role=Role.COACH,
        available_roles=(Role.COACH,),
        coach_id=2,
    )


@pytest.mark.asyncio
async def test_sequenced_sse_replay_skips_already_delivered_events() -> None:
    run = ActiveChatRun(key=(1, "k1"), request_hash="h1", thread_id="t1")
    s1 = run.emit("started", {"thread_id": "t1"})
    s2 = run.emit("token", {"delta": "Hello "})
    s3 = run.emit("token", {"delta": "world"})
    run.finish()
    assert (s1, s2, s3) == (1, 2, 3)

    chunks = [chunk async for chunk in run.subscribe(after_seq=2)]
    assert len(chunks) == 1
    assert "id: 3" in chunks[0]
    assert "world" in chunks[0]


@pytest.mark.asyncio
async def test_admin_create_cohort_without_coach_returns_selector_card_never_defaults() -> None:
    coaches = [{"user_id": 10, "name": "Priya Sharma", "email": "priya@example.com", "cohort_count": 2}]
    conn = _DummyConn()
    args = CreateCohortInput(
        cohort_code="NEW26A",
        service_line="QEA",
        stream="Java",
        required_skill="Java",
        trainee_count=20,
        start_date=date(2026, 9, 1),
        end_date=date(2026, 11, 1),
        location="Chennai",
    )
    with (
        patch("app.db.cohort_repo.get_cohort_by_code", return_value=None),
        patch("app.db.user_repo.list_active_coaches_with_counts", return_value=coaches),
    ):
        res = await cohort_tools.tool_create_cohort(conn, _admin(), args)
    assert res.ok is False
    assert res.error is not None and res.error.code == ToolErrorCode.VALIDATION_ERROR
    assert res.cards and res.cards[0]["type"] == "coach_selector"
    assert res.cards[0]["coaches"][0]["name"] == "Priya Sharma"


@pytest.mark.asyncio
async def test_admin_create_cohort_leave_unassigned_stores_null_owner() -> None:
    captured: dict[str, Any] = {}

    async def _fake_insert(_conn: Any, **kwargs: Any) -> dict[str, Any]:
        captured.update(kwargs)
        return {"cohort_id": 99, **kwargs}

    conn = _DummyConn()
    args = CreateCohortInput(
        cohort_code="NEW26U",
        service_line="QEA",
        stream="Java",
        required_skill="Java",
        trainee_count=20,
        start_date=date(2026, 9, 1),
        end_date=date(2026, 11, 1),
        location="Pune",
        leave_unassigned=True,
        source="form",
    )
    with (
        patch("app.db.cohort_repo.get_cohort_by_code", return_value=None),
        patch("app.db.cohort_repo.insert_cohort", side_effect=_fake_insert),
        patch("app.db.cohort_repo.get_cohort_by_id", return_value={"cohort_id": 99, "coach_user_id": None}),
        patch(
            "app.mcp_server.cohort_tools.allocate_locked_cohort_in_tx",
            return_value=({"cohort_id": 99, "cohort_code": "NEW26U", "coach_user_id": None}, None),
        ),
    ):
        res = await cohort_tools.tool_create_cohort(conn, _admin(), args)
    assert res.ok is True
    assert captured["coach_user_id"] is None


@pytest.mark.asyncio
async def test_coach_cannot_assign_cohort_to_another_coach() -> None:
    conn = _DummyConn()
    args = CreateCohortInput(
        cohort_code="NEW26C",
        service_line="QEA",
        stream="Java",
        required_skill="Java",
        trainee_count=20,
        start_date=date(2026, 9, 1),
        end_date=date(2026, 11, 1),
        location="Pune",
        coach_user_id=999,
    )
    with patch("app.db.cohort_repo.get_cohort_by_code", return_value=None):
        res = await cohort_tools.tool_create_cohort(conn, _coach(), args)
    assert res.ok is False
    assert res.error is not None and res.error.code == ToolErrorCode.FORBIDDEN


@pytest.mark.asyncio
async def test_invite_user_create_and_last_admin_protections() -> None:
    conn = _DummyConn()
    created_row = {"user_id": 50, "name": "New Coach", "email": "nc@example.com", "role": "COACH", "version": 0}
    with (
        patch("app.db.user_repo.create_user_row", return_value=created_row),
        patch("app.db.user_repo.create_password_reset_token", return_value=None) as tok_mock,
        patch("app.db.user_repo.set_user_invite_status", return_value=None),
    ):
        res = await user_tools.tool_create_user(
            conn, _admin(), CreateUserInput(name="New Coach", email="nc@example.com", role="COACH")
        )
    assert res.ok is True
    assert res.data is not None and res.data["invite_status"] == "INVITED"
    tok_mock.assert_awaited_once()

    # Block deactivating last remaining Admin
    with (
        patch(
            "app.db.user_repo.get_user_by_id", return_value={"user_id": 9, "role": "ADMIN", "email": "a@example.com"}
        ),
        patch("app.db.user_repo.count_admin_users", return_value=1),
    ):
        res_deact = await user_tools.tool_update_user(conn, _admin(), UpdateUserInput(user_id=9, active=False))
    assert res_deact.ok is False
    assert res_deact.error is not None and "last remaining Admin" in res_deact.error.message

    # Block email change without confirm_email_change
    with patch(
        "app.db.user_repo.get_user_by_id", return_value={"user_id": 9, "role": "COACH", "email": "old@example.com"}
    ):
        res_em = await user_tools.tool_update_user(
            conn, _admin(), UpdateUserInput(user_id=9, email="new@example.com", confirm_email_change=False)
        )
    assert res_em.ok is False
    assert res_em.error is not None and "confirm_email_change" in res_em.error.message


@pytest.mark.asyncio
async def test_deactivate_and_reset_link_and_safe_delete_blocked() -> None:
    conn = _DummyConn()
    with (
        patch(
            "app.db.user_repo.get_user_by_id",
            return_value={"user_id": 15, "role": "COACH", "email": "c@example.com", "active": True},
        ),
        patch("app.db.user_repo.update_user_fields", return_value={"user_id": 15, "role": "COACH"}),
        patch("app.db.user_repo.set_user_active", return_value={"user_id": 15, "role": "COACH", "active": False}),
        patch("app.db.user_repo.revoke_user_refresh_tokens", return_value=None) as rev_mock,
    ):
        res = await user_tools.tool_update_user(conn, _admin(), UpdateUserInput(user_id=15, active=False))
    assert res.ok is True
    rev_mock.assert_awaited_once()

    with (
        patch("app.db.user_repo.get_user_by_id", return_value={"user_id": 15, "email": "c@example.com"}),
        patch("app.db.user_repo.create_password_reset_token", return_value=None),
    ):
        res_pw = await user_tools.tool_reset_user_password(conn, _admin(), ResetUserPasswordInput(user_id=15))
    assert res_pw.ok is True
    assert res_pw.data is not None and res_pw.data["reset_link_sent"] is True
    assert "Reset link sent at" in str(res_pw.data["message"])

    with (
        patch(
            "app.db.user_repo.get_user_by_id", return_value={"user_id": 15, "role": "COACH", "email": "c@example.com"}
        ),
        patch(
            "app.db.user_repo.execute_safe_user_delete",
            side_effect=ValueError("Cohort QEA26SD001 (#1) is owned by this user."),
        ),
    ):
        res_del = await user_tools.tool_delete_user(conn, _admin(), DeleteUserInput(user_id=15))
    assert res_del.ok is False
    assert res_del.error is not None and res_del.error.code == ToolErrorCode.CONFLICT

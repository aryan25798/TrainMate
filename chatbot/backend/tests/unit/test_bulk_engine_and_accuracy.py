"""Unit tests for the unified bulk engine, record accuracy, target guard, and output guard."""

from __future__ import annotations

from datetime import date
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from app.auth.models import CallerContext, Role
from app.bulk.engine import (
    BulkValidationError,
    build_bulk_proposal,
    check_bulk_role_access,
    compute_extended_date,
)
from app.config import get_settings
from app.guardrail.output_guard import MISSING_CARD_MESSAGE, enforce_output_contract
from app.guardrail.target_guard import check_single_target_matches_context


def _make_admin() -> CallerContext:
    return CallerContext(
        user_id=1, email="admin@example.com", name="Admin", role=Role.ADMIN, available_roles=(Role.ADMIN,)
    )


def _make_coach() -> CallerContext:
    return CallerContext(
        user_id=2, email="coach@example.com", name="Coach", role=Role.COACH, available_roles=(Role.COACH,), coach_id=1
    )


def test_coach_cannot_select_or_mutate_trainers_in_bulk() -> None:
    coach = _make_coach()
    with pytest.raises(BulkValidationError) as exc:
        check_bulk_role_access(coach, "trainer", "soft_delete")
    assert exc.value.code == "FORBIDDEN"

    with pytest.raises(BulkValidationError) as exc2:
        check_bulk_role_access(coach, "cohort", "hard_delete")
    assert exc2.value.code == "FORBIDDEN"


def test_extend_date_month_end_safe() -> None:
    assert compute_extended_date(date(2026, 1, 31), months=1) == date(2026, 2, 28)
    assert compute_extended_date(date(2024, 1, 31), months=1) == date(2024, 2, 29)
    assert compute_extended_date(date(2026, 12, 31), years=1) == date(2027, 12, 31)


def test_output_guard_blocks_phantom_card_claim() -> None:
    reply, err = enforce_output_contract(
        reply_text="I will proceed to delete trainer Nihar. Please confirm or cancel using the confirmation card.",
        pending_hitl=None,
        specialist_outputs=[],
    )
    assert err == "missing_confirmation_card"
    assert reply == MISSING_CARD_MESSAGE


def test_output_guard_blocks_expects_card_flag() -> None:
    reply, err = enforce_output_contract(
        reply_text="Ready for your approval.",
        pending_hitl=None,
        specialist_outputs=[],
        expects_confirmation_card=True,
    )
    assert err == "missing_confirmation_card"
    assert reply == MISSING_CARD_MESSAGE


def test_output_guard_blocks_ungrounded_success_claim() -> None:
    reply, err = enforce_output_contract(
        reply_text="Trainer Nihar has been deleted.",
        pending_hitl=None,
        specialist_outputs=[],
    )
    assert err == "ungrounded_success_claim"
    assert "No changes have been applied" in reply


def test_output_guard_allows_real_hitl_and_real_mutation() -> None:
    reply, err = enforce_output_contract(
        reply_text="Please confirm or cancel using the confirmation card.",
        pending_hitl={"hitl_id": "abc-123"},
        specialist_outputs=[],
    )
    assert err is None
    assert "confirmation card" in reply

    reply2, err2 = enforce_output_contract(
        reply_text="Trainer Nihar has been deleted.",
        pending_hitl=None,
        specialist_outputs=[{"tool": "delete_trainer", "result": {"ok": True}}],
    )
    assert err2 is None
    assert reply2 == "Trainer Nihar has been deleted."


@pytest.mark.asyncio
async def test_target_guard_blocks_aryan_after_user_named_nihar() -> None:
    fake_snap = {
        "snapshot_id": "snap-1",
        "entity": "trainer",
        "record_ids": [4, 5],
        "sample_rows": [
            {"trainer_id": 4, "name": "Nihar"},
            {"trainer_id": 5, "name": "Aryan"},
        ],
    }
    fake_msgs = [
        {"role": "user", "content": "Delete Nihar from trainers"},
        {"role": "assistant", "content": "Found Nihar (#4) and Aryan (#5)."},
        {"role": "user", "content": "Delete him"},
    ]
    conn = AsyncMock()
    with (
        patch("app.guardrail.target_guard.snapshot_repo.get_latest_snapshot_for_thread", return_value=fake_snap),
        patch(
            "app.guardrail.target_guard.conversation_repo.list_messages_paginated",
            return_value=(fake_msgs, None, False),
        ),
    ):
        ok, msg = await check_single_target_matches_context(
            conn,
            thread_id="t-1",
            user_id=1,
            entity="trainer",
            proposed_id=5,
            proposed_name="Aryan",
        )
    assert ok is False
    assert msg is not None
    assert "Nihar" in msg and "Aryan" in msg


@pytest.mark.asyncio
async def test_bulk_proposal_enforces_unfiltered_scope_and_split_limit() -> None:
    settings = get_settings()
    admin = _make_admin()
    conn = AsyncMock()

    # 1. Unfiltered destructive request requires explicit scope_confirmed=True
    unfiltered_snap: dict[str, Any] = {
        "snapshot_id": "snap-all",
        "entity": "trainer",
        "total_count": 4,
        "content_hash": "hash123",
        "record_ids": [1, 2, 3, 4],
        "filters": {},
        "filter_summary": "All non-deleted trainers",
    }
    with (
        patch("app.bulk.engine.snapshot_repo.get_snapshot", return_value=unfiltered_snap),
        patch("app.bulk.engine.verify_snapshot_freshness", return_value=(True, 4, "hash123")),
    ):
        with pytest.raises(BulkValidationError) as exc:
            await build_bulk_proposal(
                conn,
                admin,
                settings,
                {"entity": "trainer", "operation": "soft_delete", "snapshot_id": "snap-all", "scope_confirmed": False},
            )
        assert exc.value.code == "SCOPE_CONFIRMATION_REQUIRED"
        assert exc.value.details["total_count"] == 4

    # 2. Selection of 50,000 rows without batch_limit requires splitting into 5 approvals
    huge_snap: dict[str, Any] = {
        "snapshot_id": "snap-50k",
        "entity": "trainer",
        "total_count": 50000,
        "content_hash": "hash50k",
        "record_ids": list(range(1, 50001)),
        "filters": {"has_active_cohort": False},
        "filter_summary": "Trainers where no open cohorts",
    }
    with (
        patch("app.bulk.engine.snapshot_repo.get_snapshot", return_value=huge_snap),
        patch("app.bulk.engine.verify_snapshot_freshness", return_value=(True, 50000, "hash50k")),
    ):
        with pytest.raises(BulkValidationError) as exc2:
            await build_bulk_proposal(
                conn,
                admin,
                settings,
                {"entity": "trainer", "operation": "soft_delete", "snapshot_id": "snap-50k"},
            )
        assert exc2.value.code == "BATCH_LIMIT_EXCEEDED"
        assert exc2.value.details["recommended_batches"] == 5

    # 3. 0-row selection builds a clean 0-row card
    zero_snap: dict[str, Any] = {
        "snapshot_id": "snap-0",
        "entity": "trainer",
        "total_count": 0,
        "content_hash": "hash0",
        "record_ids": [],
        "filters": {"has_active_cohort": False},
        "filter_summary": "Trainers where no open cohorts",
    }
    with (
        patch("app.bulk.engine.snapshot_repo.get_snapshot", return_value=zero_snap),
        patch("app.bulk.engine.verify_snapshot_freshness", return_value=(True, 0, "hash0")),
        patch("app.bulk.engine.trainer_repo.count_trainers_filtered", return_value=0),
    ):
        prop = await build_bulk_proposal(
            conn,
            admin,
            settings,
            {"entity": "trainer", "operation": "soft_delete", "snapshot_id": "snap-0"},
        )
        assert prop["total_count"] == 0
        assert "0 matching" in prop["consequence_summary"]

    # 4. Stale snapshot rejected
    with (
        patch("app.bulk.engine.snapshot_repo.get_snapshot", return_value=unfiltered_snap),
        patch("app.bulk.engine.verify_snapshot_freshness", return_value=(False, 5, "hash_changed")),
    ):
        with pytest.raises(BulkValidationError) as exc3:
            await build_bulk_proposal(
                conn,
                admin,
                settings,
                {"entity": "trainer", "operation": "soft_delete", "snapshot_id": "snap-all", "scope_confirmed": True},
            )
        assert exc3.value.code == "STALE_SNAPSHOT"

    # 5. Direct current_workload edit forbidden
    with pytest.raises(BulkValidationError) as exc4:
        await build_bulk_proposal(
            conn,
            admin,
            settings,
            {
                "entity": "trainer",
                "operation": "update_trainers",
                "snapshot_id": "snap-all",
                "values": {"current_workload": 0},
            },
        )
    assert exc4.value.code == "VALIDATION_ERROR"

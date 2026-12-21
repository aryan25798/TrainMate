"""Deterministic replay tests for the 3 screenshot failure scenarios (Section 7)."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from app.auth.models import CallerContext, Role
from app.bulk.engine import BulkValidationError, build_bulk_proposal
from app.config import get_settings
from app.guardrail.output_guard import MISSING_CARD_MESSAGE, enforce_output_contract
from app.guardrail.target_guard import check_single_target_matches_context


@pytest.mark.asyncio
async def test_replay_screenshot_1_no_batches_uses_snapshot_and_blocks_phantom_intent() -> None:
    """Screenshot 1: 'Delete all trainers with no batches' must not say 'I will proceed' without a card."""
    reply, err = enforce_output_contract(
        reply_text="I will proceed to delete trainer Nihar. Please confirm or cancel using the confirmation card.",
        pending_hitl=None,
        specialist_outputs=[{"tool": "list_trainers", "result": {"ok": True}}],
    )
    assert err == "missing_confirmation_card"
    assert reply == MISSING_CARD_MESSAGE


@pytest.mark.asyncio
async def test_replay_screenshot_2_delete_him_blocks_wrong_trainer_aryan() -> None:
    """Screenshot 2: 'Delete him' after naming Nihar MUST block a card targeting Aryan (#5)."""
    snap = {
        "snapshot_id": "snap-ss2",
        "entity": "trainer",
        "record_ids": [4, 5],
        "sample_rows": [{"trainer_id": 4, "name": "Nihar"}, {"trainer_id": 5, "name": "Aryan"}],
    }
    history = [
        {"role": "assistant", "content": "Nihar has no batches assigned."},
        {"role": "user", "content": "Delete him"},
    ]
    conn = AsyncMock()
    with (
        patch("app.guardrail.target_guard.snapshot_repo.get_latest_snapshot_for_thread", return_value=snap),
        patch(
            "app.guardrail.target_guard.conversation_repo.list_messages_paginated", return_value=(history, None, False)
        ),
    ):
        allowed, reason = await check_single_target_matches_context(
            conn, thread_id="ss-2", user_id=1, entity="trainer", proposed_id=5, proposed_name="Aryan"
        )
    assert allowed is False
    assert reason is not None and "Nihar" in reason and "Aryan" in reason


@pytest.mark.asyncio
async def test_replay_screenshot_3_delete_all_requires_scope_and_typed_confirm_blocked() -> None:
    """Screenshot 3: unfiltered 'Delete all trainers' requires scope count; bare 'Confirm' does nothing."""
    settings = get_settings()
    admin = CallerContext(
        user_id=1, email="admin@example.com", name="Admin", role=Role.ADMIN, available_roles=(Role.ADMIN,)
    )
    snap = {
        "snapshot_id": "snap-ss3",
        "entity": "trainer",
        "total_count": 6,
        "content_hash": "abc",
        "record_ids": [1, 2, 3, 6, 7, 8],
        "filters": {},
        "filter_summary": "All non-deleted trainers",
    }
    conn = AsyncMock()
    with (
        patch("app.bulk.engine.snapshot_repo.get_snapshot", return_value=snap),
        patch("app.bulk.engine.verify_snapshot_freshness", return_value=(True, 6, "abc")),
        pytest.raises(BulkValidationError) as exc,
    ):
        await build_bulk_proposal(
            conn, admin, settings, {"entity": "trainer", "operation": "soft_delete", "snapshot_id": "snap-ss3"}
        )
    assert exc.value.code == "SCOPE_CONFIRMATION_REQUIRED"
    assert exc.value.details["total_count"] == 6

    reply, err = enforce_output_contract(
        reply_text="Please confirm or cancel using the confirmation card.",
        pending_hitl=None,
        specialist_outputs=[],
    )
    assert err == "missing_confirmation_card"
    assert reply == MISSING_CARD_MESSAGE

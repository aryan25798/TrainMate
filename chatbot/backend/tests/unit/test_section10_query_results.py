"""Unit tests for Section 10: one component, one line of text, no duplicate markdown tables, greeting-safe titles."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock

import pytest
from app.api.routers.agent import _is_greeting_message
from app.auth.models import CallerContext, Role
from app.guardrail.output_guard import enforce_output_contract, has_markdown_pipe_table
from app.mcp_server.cohort_tools import tool_search_cohorts
from app.mcp_server.schemas import SearchCohortsInput


def _admin() -> CallerContext:
    return CallerContext(
        user_id=6,
        email="admin01@cognizant.com",
        name="Admin User",
        role=Role.ADMIN,
        available_roles=[Role.ADMIN],
    )


def test_output_guard_strips_pipe_table_and_filler_when_result_table_present() -> None:
    cards = [
        {
            "type": "result_table",
            "entity": "cohort",
            "total_count": 10,
            "filter_summary": "active cohorts",
            "rows": [],
        }
    ]
    verbose_reply = (
        "Here are the details of all active cohorts:\n"
        "| Cohort ID | Cohort Code | Status |\n"
        "| --- | --- | --- |\n"
        "| 7 | Cohort1 | UNASSIGNED |\n"
        "If you need any further details, feel free to ask!"
    )
    cleaned, err = enforce_output_contract(
        reply_text=verbose_reply,
        pending_hitl=None,
        specialist_outputs=[],
        cards=cards,
    )
    assert err is None
    assert not has_markdown_pipe_table(cleaned)
    assert len(cleaned.split()) <= 15
    assert "10" in cleaned
    assert "cohort" in cleaned.lower()


def test_output_guard_formats_zero_match_empty_state_line() -> None:
    cards = [
        {
            "type": "result_table",
            "entity": "cohort",
            "total_count": 0,
            "filter_summary": "cohorts matching Denver, UNASSIGNED",
            "rows": [],
        }
    ]
    cleaned, err = enforce_output_contract(
        reply_text="",
        pending_hitl=None,
        specialist_outputs=[],
        cards=cards,
    )
    assert err is None
    assert "No cohorts match" in cleaned
    assert len(cleaned.split()) <= 15


def test_greeting_messages_are_not_used_as_thread_titles() -> None:
    assert _is_greeting_message("hi") is True
    assert _is_greeting_message("Hello!") is True
    assert _is_greeting_message("Good morning") is True
    assert _is_greeting_message("list all cohorts") is False
    assert _is_greeting_message("show active trainers") is False


@pytest.mark.asyncio
async def test_search_cohorts_emits_result_table_even_when_zero_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.db.cohort_repo.search_cohorts", AsyncMock(return_value=[]))
    monkeypatch.setattr("app.db.cohort_repo.count_cohorts_filtered", AsyncMock(return_value=0))
    conn: Any = object()
    res = await tool_search_cohorts(
        conn,
        _admin(),
        SearchCohortsInput(query="Denver", status="UNASSIGNED"),
    )
    assert res.ok is True
    assert len(res.cards) == 1
    card = res.cards[0]
    assert card["type"] == "result_table"
    assert card["total_count"] == 0
    assert "Denver" in card["filter_summary"]
    assert "UNASSIGNED" in card["filter_summary"]


def test_output_guard_strips_pipe_table_when_result_set_id_present() -> None:
    cards = [
        {
            "type": "summary",
            "entity": "trainer",
            "result_set_id": "rs-abc123",
            "total_count": 4,
            "filter_summary": "active trainers",
        }
    ]
    reply_with_table = (
        "4 active trainers:\n"
        "| ID | Name |\n"
        "| --- | --- |\n"
        "| 1 | Rahul |\n"
    )
    cleaned, err = enforce_output_contract(
        reply_text=reply_with_table,
        pending_hitl=None,
        specialist_outputs=[],
        cards=cards,
    )
    assert err is None
    assert not has_markdown_pipe_table(cleaned)
    assert len(cleaned.split()) <= 15
    assert "4" in cleaned

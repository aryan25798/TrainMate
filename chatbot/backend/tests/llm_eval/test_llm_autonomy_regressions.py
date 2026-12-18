"""LLM autonomy regression suite (Section 9.1): bulk +8m worked example, count mismatch, typed yes, loop breaker."""

from __future__ import annotations

import json
from datetime import date
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.agents.specialists import run_specialist
from app.agents.supervisor import run_supervisor
from app.auth.models import CallerContext, Role
from app.llm.base import LLMResponse, LLMToolCall
from app.mcp_server.schemas import CalculateDateInput, ToolErrorCode, ToolErrorModel, ToolExecutionResult
from app.mcp_server.utility_tools import tool_calculate_date


def _admin() -> CallerContext:
    return CallerContext(
        user_id=6,
        email="admin@cognizant.com",
        name="Admin",
        role=Role.ADMIN,
        available_roles=(Role.ADMIN,),
    )


@pytest.mark.asyncio
async def test_calculate_date_month_end_precision() -> None:
    r1 = await tool_calculate_date(
        MagicMock(), _admin(), CalculateDateInput(base_date=date(2026, 12, 31), months=8)
    )
    assert r1.data is not None and r1.data["result_date"] == "2027-08-31"

    r2 = await tool_calculate_date(
        MagicMock(), _admin(), CalculateDateInput(base_date=date(2027, 6, 16), months=8)
    )
    assert r2.data is not None and r2.data["result_date"] == "2028-02-16"

    r3 = await tool_calculate_date(
        MagicMock(), _admin(), CalculateDateInput(base_date=date(2026, 1, 31), months=1)
    )
    assert r3.data is not None and r3.data["result_date"] == "2026-02-28"


@pytest.mark.asyncio
async def test_four_trainer_bulk_extend_8_months_produces_single_hitl_card() -> None:
    """Worked example: list_trainers -> 4x calculate_date -> 1x update_trainers -> 1 bulk HITL card."""
    admin = _admin()
    trainers = [
        {"trainer_id": 1, "name": "Rahul Kumar", "available_till": "2026-12-31"},
        {"trainer_id": 2, "name": "Priya Nair", "available_till": "2026-12-31"},
        {"trainer_id": 3, "name": "Arjun Mehta", "available_till": "2026-12-31"},
        {"trainer_id": 4, "name": "Nihar", "available_till": "2027-06-16"},
    ]

    llm_steps = iter(
        [
            LLMResponse(
                content="",
                tool_calls=[LLMToolCall(id="c1", name="list_trainers", arguments={"limit": 50})],
                provider="openai",
                model="gpt-4o-mini",
            ),
            LLMResponse(
                content="",
                tool_calls=[
                    LLMToolCall(
                        id=f"d{t['trainer_id']}",
                        name="calculate_date",
                        arguments={"base_date": t["available_till"], "months": 8},
                    )
                    for t in trainers
                ],
                provider="openai",
                model="gpt-4o-mini",
            ),
            LLMResponse(
                content="",
                tool_calls=[
                    LLMToolCall(
                        id="u1",
                        name="update_trainers",
                        arguments={
                            "updates": [
                                {"trainer_id": 1, "available_till": "2027-08-31"},
                                {"trainer_id": 2, "available_till": "2027-08-31"},
                                {"trainer_id": 3, "available_till": "2027-08-31"},
                                {"trainer_id": 4, "available_till": "2028-02-16"},
                            ]
                        },
                    )
                ],
                provider="openai",
                model="gpt-4o-mini",
            ),
        ]
    )

    mock_llm = MagicMock()
    mock_llm.generate = AsyncMock(side_effect=lambda **_: next(llm_steps))

    preview_rows = [
        {"target": "Rahul Kumar", "field": "available_till", "old_value": "2026-12-31", "new_value": "2027-08-31"},
        {"target": "Priya Nair", "field": "available_till", "old_value": "2026-12-31", "new_value": "2027-08-31"},
        {"target": "Arjun Mehta", "field": "available_till", "old_value": "2026-12-31", "new_value": "2027-08-31"},
        {"target": "Nihar", "field": "available_till", "old_value": "2027-06-16", "new_value": "2028-02-16"},
    ]

    async def _mock_call_tool(
        *, caller: CallerContext, tool_name: str, arguments: dict[str, Any], **_: Any
    ) -> ToolExecutionResult:
        if tool_name == "list_trainers":
            return ToolExecutionResult(ok=True, tool_name=tool_name, data={"count": 4, "trainers": trainers})
        if tool_name == "calculate_date":
            return await tool_calculate_date(
                MagicMock(),
                caller,
                CalculateDateInput.model_validate(arguments),
            )
        if tool_name == "update_trainers":
            assert len(arguments["updates"]) == 4
            hitl_req = {
                "hitl_id": "11111111-1111-1111-1111-111111111111",
                "thread_id": "t-bulk",
                "action_name": "Bulk Update Trainers",
                "tool_name": "update_trainers",
                "target_ids": ["trainer:1", "trainer:2", "trainer:3", "trainer:4"],
                "consequence_summary": "Update 4 trainer record(s): Rahul Kumar, Priya Nair, Arjun Mehta, Nihar.",
                "preview_rows": preview_rows,
                "status": "PENDING",
                "expires_at": "2026-12-31T00:00:00Z",
            }
            return ToolExecutionResult(
                ok=False,
                tool_name=tool_name,
                data={"hitl_request": hitl_req},
                error=ToolErrorModel(code=ToolErrorCode.CONFIRMATION_REQUIRED, message="Confirmation required"),
                cards=[{"type": "hitl_confirmation", "hitl": hitl_req}],
            )
        raise AssertionError(f"Unexpected tool: {tool_name}")

    mock_mcp = MagicMock()
    mock_mcp.call_tool = AsyncMock(side_effect=_mock_call_tool)

    out = await run_specialist(
        "trainer_capacity",
        {
            "caller": admin.model_dump(mode="json"),
            "thread_id": "t-bulk",
            "messages": [{"role": "user", "content": "Extend every trainer's end date by 8 months"}],
            "routing_reason": "Extend every trainer's available_till by 8 months",
            "tool_depth": 0,
            "max_tool_depth": 25,
        },
        llm_router=mock_llm,
        mcp_client=mock_mcp,
    )
    assert out["pending_hitl"] is not None
    assert len(out["pending_hitl"]["preview_rows"]) == 4
    assert "auto" not in json.dumps(out["pending_hitl"]).lower()


@pytest.mark.asyncio
async def test_count_mismatch_asks_one_question_naming_all_four_without_mutating() -> None:
    admin = _admin()
    trainers = [
        {"trainer_id": 1, "name": "Rahul Kumar", "available_till": "2026-12-31"},
        {"trainer_id": 2, "name": "Priya Nair", "available_till": "2026-12-31"},
        {"trainer_id": 3, "name": "Arjun Mehta", "available_till": "2026-12-31"},
        {"trainer_id": 4, "name": "Nihar", "available_till": "2027-06-16"},
    ]
    llm_steps = iter(
        [
            LLMResponse(
                content="",
                tool_calls=[LLMToolCall(id="c1", name="list_trainers", arguments={"limit": 50})],
                provider="openai",
                model="gpt-4o-mini",
            ),
            LLMResponse(
                content=(
                    "You mentioned 3 trainers, but 4 trainers exist in the database: "
                    "Rahul Kumar, Priya Nair, Arjun Mehta, and Nihar. "
                    "Should I update all 4 trainers' end dates to 2028-12-18?"
                ),
                tool_calls=[],
                provider="openai",
                model="gpt-4o-mini",
            ),
        ]
    )
    mock_llm = MagicMock()
    mock_llm.generate = AsyncMock(side_effect=lambda **_: next(llm_steps))
    mock_mcp = MagicMock()
    mock_mcp.call_tool = AsyncMock(
        return_value=ToolExecutionResult(ok=True, tool_name="list_trainers", data={"count": 4, "trainers": trainers})
    )

    out = await run_specialist(
        "trainer_capacity",
        {
            "caller": admin.model_dump(mode="json"),
            "thread_id": "t-mismatch",
            "messages": [{"role": "user", "content": "Set end date for all 3 trainers to 2028-12-18"}],
            "routing_reason": "Inspect trainers before setting end date",
            "tool_depth": 0,
            "max_tool_depth": 25,
        },
        llm_router=mock_llm,
        mcp_client=mock_mcp,
    )
    assert out["pending_hitl"] is None
    mock_mcp.call_tool.assert_awaited_once()
    assert "Nihar" in out["specialist_outputs"][-1]["summary"]


@pytest.mark.asyncio
async def test_typed_yes_with_pending_hitl_executes_nothing() -> None:
    admin = _admin()
    captured_messages: list[Any] = []

    async def _capture_generate(*, messages: list[Any], **_: Any) -> LLMResponse:
        captured_messages.extend(messages)
        return LLMResponse(
            content="",
            tool_calls=[
                LLMToolCall(
                    id="f1",
                    name="finish_response",
                    arguments={"reply": "Please click Confirm or Cancel on the confirmation card above."},
                )
            ],
            provider="openai",
            model="gpt-4o-mini",
        )

    mock_llm = MagicMock()
    mock_llm.generate = AsyncMock(side_effect=_capture_generate)

    out = await run_supervisor(
        {
            "caller": admin.model_dump(mode="json"),
            "thread_id": "t-yes",
            "messages": [{"role": "user", "content": "yes"}],
            "existing_pending_hitl": {
                "hitl_id": "22222222-2222-2222-2222-222222222222",
                "action_name": "Bulk Update Trainers",
                "consequence_summary": "Update 4 trainer record(s).",
            },
            "turn_count": 0,
            "max_turns": 12,
        },
        mock_llm,
    )
    assert out["next_agent"] == "finish"
    assert "confirmation card" in out["final_response"].lower()
    assert "ACTIVE PENDING CONFIRMATION CARD" in captured_messages[0].content


@pytest.mark.asyncio
async def test_duplicate_tool_call_loop_breaker_terminates_cleanly() -> None:
    admin = _admin()
    mock_llm = MagicMock()
    # Model keeps emitting the exact same call twice
    mock_llm.generate = AsyncMock(
        return_value=LLMResponse(
            content="",
            tool_calls=[LLMToolCall(id="dup", name="list_trainers", arguments={"limit": 50})],
            provider="openai",
            model="gpt-4o-mini",
        )
    )
    mock_mcp = MagicMock()
    mock_mcp.call_tool = AsyncMock(
        return_value=ToolExecutionResult(ok=True, tool_name="list_trainers", data={"count": 0, "trainers": []})
    )

    out = await run_specialist(
        "trainer_capacity",
        {
            "caller": admin.model_dump(mode="json"),
            "thread_id": "t-loop",
            "messages": [{"role": "user", "content": "list trainers"}],
            "routing_reason": "list trainers",
            "tool_depth": 0,
            "max_tool_depth": 25,
        },
        llm_router=mock_llm,
        mcp_client=mock_mcp,
    )
    # Executed once, stopped on the 2nd identical call
    assert mock_mcp.call_tool.await_count == 1
    assert any("repeated identical call" in str(o.get("error", "")) for o in out["specialist_outputs"])

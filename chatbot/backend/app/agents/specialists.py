"""Specialist agent runners executing MCP tools through the deterministic Guardrail."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from app.agents.guardrail_node import EventCallback, guarded_tool_call
from app.agents.prompts import get_charter_version, load_agent_prompt
from app.agents.state import AgentState
from app.auth.models import CallerContext
from app.guardrail.policy import check_tool_role
from app.llm.base import LLMMessage, LLMProviderError, LLMToolDefinition
from app.llm.router import LLMRouter, TokenBudgetExceededError
from app.mcp_server.client import MCPToolClient
from app.mcp_server.registry import TOOL_REGISTRY
from app.mcp_server.schemas import ToolErrorCode

AGENT_TOOL_GROUPS: dict[str, tuple[str, ...]] = {
    "cohort_allocation": (
        "search_cohorts",
        "get_cohort",
        "create_cohort",
        "update_cohort",
        "update_cohorts",
        "change_cohort_status",
        "override_cohort_status",
        "delete_cohort",
        "delete_cohorts",
        "run_allocation",
        "explain_allocation",
        "reallocate_cohort",
        "override_trainer",
        "get_current_date",
        "calculate_date",
        "select_records",
        "propose_bulk_change",
        "get_bulk_job_status",
    ),
    "trainer_capacity": (
        "search_trainers",
        "list_trainers",
        "get_trainer_capacity",
        "check_trainer_eligibility",
        "create_trainer",
        "update_trainers",
        "delete_trainer",
        "set_trainer_availability",
        "get_current_date",
        "calculate_date",
        "select_records",
        "propose_bulk_change",
        "get_bulk_job_status",
    ),
    "email_intake": (
        "list_unprocessed_emails",
        "check_duplicate_cohort",
        "send_simulated_email",
    ),
    "mailbox_reporting": (
        "get_unread_count",
        "list_notifications",
        "mark_notifications_read",
        "create_notification",
        "delete_notification",
        "get_dashboard_summary",
        "get_allocation_summary",
        "list_users",
        "create_user",
        "update_user",
        "delete_user",
        "reset_user_password",
        "list_audit_logs",
    ),
}


def _tool_defs_for_agent(agent_name: str, caller: CallerContext | None = None) -> list[LLMToolDefinition]:
    defs: list[LLMToolDefinition] = []
    for name in AGENT_TOOL_GROUPS[agent_name]:
        if caller is not None and not check_tool_role(caller, name).allowed:
            continue
        spec = TOOL_REGISTRY[name]
        schema = spec.input_model.model_json_schema()
        defs.append(
            LLMToolDefinition(
                name=spec.name,
                description=spec.description,
                parameters_schema=schema,
            )
        )
    return defs


async def run_specialist(
    agent_name: str,
    state: AgentState,
    *,
    llm_router: LLMRouter,
    mcp_client: MCPToolClient,
    event_cb: EventCallback | None = None,
) -> dict[str, Any]:
    """Run one specialist's bounded LLM tool-calling loop."""
    caller = CallerContext.model_validate(state["caller"])
    thread_id = str(state["thread_id"])
    request_id = state.get("request_id")
    idempotency_key = state.get("idempotency_key")
    tool_depth = int(state.get("tool_depth", 0))
    max_tool_depth = int(state.get("max_tool_depth", 25))

    tool_defs = _tool_defs_for_agent(agent_name, caller)
    permitted_summary = "\n".join(f"- {t.name}: {t.description}" for t in tool_defs) or "- (none permitted)"
    system_prompt = (
        f"{load_agent_prompt(agent_name)}\n\n"
        f"Verified Caller Context: role={caller.role.value}, user_id={caller.user_id}, "
        f"trainer_id={caller.trainer_id}, charter_version={get_charter_version()}.\n"
        f"Permitted tools for this role:\n{permitted_summary}"
    )
    user_task = state.get("routing_reason") or ""
    llm_messages: list[LLMMessage] = [LLMMessage(role="system", content=system_prompt)]
    for msg in state.get("messages", [])[-12:]:
        r = str(msg.get("role", "user"))
        if r in {"user", "assistant"}:
            llm_messages.append(LLMMessage(role=r, content=str(msg.get("content", ""))))
    if user_task:
        llm_messages.append(LLMMessage(role="user", content=f"Supervisor assignment: {user_task}"))

    collected_outputs = list(state.get("specialist_outputs", []))
    collected_events = list(state.get("tool_events", []))
    collected_cards = list(state.get("cards", []))
    pending_hitl = state.get("pending_hitl")
    seen_calls: set[tuple[str, str]] = set()

    for _step in range(12):
        if tool_depth >= max_tool_depth:
            collected_outputs.append(
                {"agent": agent_name, "error": f"Maximum tool call depth ({max_tool_depth}) reached."}
            )
            break

        try:
            resp = await llm_router.generate(
                user_id=caller.user_id,
                messages=llm_messages,
                tools=tool_defs,
                temperature=0.0,
            )
        except (TokenBudgetExceededError, LLMProviderError) as exc:
            collected_outputs.append({"agent": agent_name, "error": str(exc)})
            return {
                "specialist_outputs": collected_outputs,
                "tool_events": collected_events,
                "cards": collected_cards,
                "pending_hitl": pending_hitl,
                "tool_depth": tool_depth,
                "error_message": str(exc),
            }

        if not resp.tool_calls:
            collected_outputs.append({"agent": agent_name, "summary": resp.content})
            break

        llm_messages.append(LLMMessage(role="assistant", content=resp.content, tool_calls=resp.tool_calls))

        stop_for_hitl = False
        duplicate_detected = False
        step_calls: set[tuple[str, str]] = set()
        valid_calls: list[Any] = []
        for tc in resp.tool_calls:
            if tool_depth >= max_tool_depth:
                break
            call_sig = (tc.name, json.dumps(tc.arguments, sort_keys=True, default=str))
            if call_sig in seen_calls:
                collected_outputs.append(
                    {
                        "agent": agent_name,
                        "error": f"Stopped repeated identical call to '{tc.name}' with no new information.",
                    }
                )
                duplicate_detected = True
                break
            step_calls.add(call_sig)
            valid_calls.append(tc)

        all_readonly = all(
            not (TOOL_REGISTRY.get(tc.name) and TOOL_REGISTRY[tc.name].is_mutating) for tc in valid_calls
        )

        async def _exec_tc(tc: Any) -> Any:
            return await guarded_tool_call(
                mcp_client=mcp_client,
                caller=caller,
                tool_name=tc.name,
                arguments=tc.arguments,
                thread_id=thread_id,
                idempotency_key=idempotency_key,
                request_id=request_id,
                event_cb=event_cb,
            )

        if all_readonly and len(valid_calls) > 1:
            results = await asyncio.gather(*(_exec_tc(tc) for tc in valid_calls))
        else:
            results = []
            for tc in valid_calls:
                res = await _exec_tc(tc)
                results.append(res)
                if res.error and res.error.code == ToolErrorCode.CONFIRMATION_REQUIRED:
                    break

        tool_depth += len(results)
        for tc, result in zip(valid_calls, results, strict=False):
            result_payload = result.model_dump(mode="json")
            is_hitl_pause = bool(result.error and result.error.code == ToolErrorCode.CONFIRMATION_REQUIRED)
            collected_events.append(
                {
                    "agent": agent_name,
                    "tool": tc.name,
                    "ok": True if is_hitl_pause else result.ok,
                    "step_status": "succeeded" if (result.ok or is_hitl_pause) else "failed",
                    "summary": "Waiting for your confirmation" if is_hitl_pause else None,
                    "error": None if is_hitl_pause else (result.error.message if result.error else None),
                }
            )
            if result.cards:
                collected_cards.extend(result.cards)

            collected_outputs.append({"agent": agent_name, "tool": tc.name, "result": result_payload})
            llm_messages.append(
                LLMMessage(
                    role="tool",
                    name=tc.name,
                    tool_call_id=tc.id,
                    content=json.dumps(result_payload, default=str),
                )
            )
            if is_hitl_pause and result.data:
                pending_hitl = result.data.get("hitl_request")
                stop_for_hitl = True
                break

        seen_calls.update(step_calls)
        if stop_for_hitl or duplicate_detected:
            break

    return {
        "specialist_outputs": collected_outputs,
        "tool_events": collected_events,
        "cards": collected_cards,
        "pending_hitl": pending_hitl,
        "tool_depth": tool_depth,
    }

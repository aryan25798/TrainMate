"""RBAC & HITL Guardrail agent node and deterministic pre-execution gate."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from app.agents.state import AgentState
from app.auth.models import CallerContext
from app.guardrail.policy import check_tool_role
from app.mcp_server.client import MCPToolClient
from app.mcp_server.schemas import ToolErrorCode, ToolErrorModel, ToolExecutionResult
from app.observability.metrics import AUTH_DENIALS_TOTAL

EventCallback = Callable[[str, dict[str, Any]], Awaitable[None]]


async def guardrail_node(state: AgentState) -> dict[str, Any]:
    """Validate state caller and route transitions before any specialist runs."""
    caller_dict = state.get("caller") or {}
    try:
        CallerContext.model_validate(caller_dict)
    except Exception:
        AUTH_DENIALS_TOTAL.labels(layer="graph_guardrail").inc()
        return {
            "next_agent": "finish",
            "error_message": "Invalid verified caller context in graph state",
        }
    if state.get("pending_hitl") is not None:
        return {"next_agent": "finish"}
    return {}


async def guarded_tool_call(
    *,
    mcp_client: MCPToolClient,
    caller: CallerContext,
    tool_name: str,
    arguments: dict[str, Any],
    thread_id: str,
    idempotency_key: str | None,
    request_id: str | None,
    event_cb: EventCallback | None = None,
) -> ToolExecutionResult:
    """Run deterministic RBAC policy check, emit typed events, and invoke MCP client."""
    decision = check_tool_role(caller, tool_name)
    if not decision.allowed:
        AUTH_DENIALS_TOTAL.labels(layer="guardrail_node").inc()
        res = ToolExecutionResult(
            ok=False,
            tool_name=tool_name,
            error=ToolErrorModel(code=ToolErrorCode.FORBIDDEN, message=decision.reason),
        )
        if event_cb:
            await event_cb("tool_finished", {"tool": tool_name, "ok": False, "error": decision.reason})
        return res

    if event_cb:
        await event_cb("tool_started", {"tool": tool_name})

    res = await mcp_client.call_tool(
        caller=caller,
        tool_name=tool_name,
        arguments=arguments,
        thread_id=thread_id,
        idempotency_key=idempotency_key,
        request_id=request_id,
    )

    if res.error and res.error.code == ToolErrorCode.CONFIRMATION_REQUIRED and res.data:
        hitl_req = res.data.get("hitl_request")
        if event_cb:
            await event_cb(
                "tool_finished",
                {
                    "tool": tool_name,
                    "ok": True,
                    "step_status": "succeeded",
                    "summary": "Waiting for your confirmation",
                },
            )
            if isinstance(hitl_req, dict):
                await event_cb("confirmation_required", hitl_req)
    elif event_cb:
        await event_cb(
            "tool_finished",
            {
                "tool": tool_name,
                "ok": res.ok,
                "step_status": "succeeded" if res.ok else "failed",
                "summary": _summarize_tool_result(res),
                "error": None if res.ok else (res.error.message if res.error else "Failed"),
            },
        )
    return res


def _summarize_tool_result(res: ToolExecutionResult) -> str:
    if res.error and res.error.code == ToolErrorCode.CONFIRMATION_REQUIRED:
        return "Waiting for your confirmation"
    if not res.ok:
        return res.error.message if res.error else "Failed"
    data = res.data or {}
    if "total_count" in data and res.tool_name in {
        "select_records",
        "list_trainers",
        "search_trainers",
        "search_cohorts",
    }:
        noun = "record"
        if "trainers" in data or data.get("entity") == "trainer":
            noun = "trainer"
        elif "cohorts" in data or data.get("entity") == "cohort":
            noun = "cohort"
        cnt = int(data["total_count"])
        return f"Found {cnt} {noun}{'' if cnt == 1 else 's'}"
    if "candidates" in data and isinstance(data["candidates"], list):
        cnt = len(data["candidates"])
        return f"Matched {cnt} candidate{'' if cnt == 1 else 's'}"
    if "coaches" in data and isinstance(data["coaches"], list):
        cnt = len(data["coaches"])
        return f"Found {cnt} active coach{'' if cnt == 1 else 'es'}"
    if "count" in data:
        cnt = int(data["count"])
        return f"Found {cnt} result{'' if cnt == 1 else 's'}"
    if "unread_count" in data:
        return f"{data['unread_count']} unread"
    if "marked_read" in data:
        return f"Marked {data['marked_read']} read"
    if "cohort" in data and isinstance(data["cohort"], dict):
        c = data["cohort"]
        return f"Cohort {c.get('cohort_code', '')} ({c.get('status', '')})"
    if res.tool_name == "read_back":
        if str(data.get("status", "")).upper() in {"RUNNING", "PENDING"}:
            return str(data.get("message") or "Job still running")
        return f"Verified {len(data.get('records') or [])} stored record(s)"
    return "Done"

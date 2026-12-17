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
        if event_cb and isinstance(hitl_req, dict):
            await event_cb("confirmation_required", hitl_req)
    elif event_cb:
        await event_cb(
            "tool_finished",
            {
                "tool": tool_name,
                "ok": res.ok,
                "summary": _summarize_tool_result(res),
            },
        )
    return res


def _summarize_tool_result(res: ToolExecutionResult) -> str:
    if not res.ok:
        return res.error.message if res.error else "Failed"
    data = res.data or {}
    if "count" in data:
        return f"{data['count']} result(s)"
    if "unread_count" in data:
        return f"{data['unread_count']} unread"
    if "marked_read" in data:
        return f"Marked {data['marked_read']} read"
    if "cohort" in data and isinstance(data["cohort"], dict):
        c = data["cohort"]
        return f"Cohort {c.get('cohort_code', '')} ({c.get('status', '')})"
    return "Completed"

"""Compiled LangGraph workflow backed by AsyncPostgresSaver (compiled once at startup)."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextvars import ContextVar
from functools import partial
from typing import Any

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.graph import END, START, StateGraph

from app.agents.guardrail_node import EventCallback, guarded_tool_call, guardrail_node
from app.agents.specialists import run_specialist
from app.agents.state import AgentState
from app.agents.supervisor import run_supervisor
from app.auth.models import CallerContext
from app.config import Settings
from app.db.pool import DatabaseManager
from app.llm.router import LLMRouter
from app.mcp_server.client import MCPToolClient
from app.mcp_server.registry import TOOL_REGISTRY
from app.mcp_server.schemas import ToolErrorCode
from app.observability.perf import ctx_perf_node

_ctx_event_cb: ContextVar[EventCallback | None] = ContextVar("graph_event_cb", default=None)


class AgentOrchestrator:
    """Builds and runs the checkpointed LangGraph multi-agent system."""

    def __init__(
        self,
        db: DatabaseManager,
        llm_router: LLMRouter,
        mcp_client: MCPToolClient,
        settings: Settings,
    ) -> None:
        self._db = db
        self._llm = llm_router
        self._mcp = mcp_client
        self._settings = settings
        self._checkpointer: AsyncPostgresSaver | Any | None = None
        self._compiled_graph: Any | None = None
        self._compiled_for_cp_id: int | None = None

    def init_checkpointer(self) -> None:
        """Bind AsyncPostgresSaver to direct_pool and compile graph ONCE at startup."""
        if self._db.direct_pool is None:
            raise RuntimeError("direct_pool must be open before initializing PostgresSaver")
        self._checkpointer = AsyncPostgresSaver(self._db.direct_pool)
        self._compiled_graph = self._compile_graph(self._checkpointer)
        self._compiled_for_cp_id = id(self._checkpointer)

    def _compile_graph(self, checkpointer: Any) -> Any:
        async def _supervisor_node(state: AgentState) -> dict[str, Any]:
            tok = ctx_perf_node.set("supervisor")
            try:
                return await run_supervisor(
                    state,
                    self._llm,
                    max_output_tokens=self._settings.llm_max_output_tokens,
                )
            finally:
                ctx_perf_node.reset(tok)

        async def _direct_tools_node(state: AgentState) -> dict[str, Any]:
            tok = ctx_perf_node.set("direct_tools")
            try:
                return await self._run_direct_tools(state)
            finally:
                ctx_perf_node.reset(tok)

        async def _specialist_node(agent_name: str, state: AgentState) -> dict[str, Any]:
            tok = ctx_perf_node.set(agent_name)
            try:
                return await run_specialist(
                    agent_name,
                    state,
                    llm_router=self._llm,
                    mcp_client=self._mcp,
                    event_cb=_ctx_event_cb.get(),
                )
            finally:
                ctx_perf_node.reset(tok)

        def _route_after_supervisor(state: AgentState) -> str:
            target = state.get("next_agent", "finish")
            if target in {
                "direct_tools",
                "cohort_allocation",
                "trainer_capacity",
                "email_intake",
                "mailbox_reporting",
            }:
                return "guardrail"
            return END

        def _route_after_guardrail(state: AgentState) -> str:
            target = state.get("next_agent", "finish")
            if target in {
                "direct_tools",
                "cohort_allocation",
                "trainer_capacity",
                "email_intake",
                "mailbox_reporting",
            }:
                return target
            return END

        builder = StateGraph(AgentState)
        builder.add_node("supervisor", _supervisor_node)
        builder.add_node("guardrail", guardrail_node)
        builder.add_node("direct_tools", _direct_tools_node)
        for name in ("cohort_allocation", "trainer_capacity", "email_intake", "mailbox_reporting"):
            builder.add_node(name, partial(_specialist_node, name))

        builder.add_edge(START, "supervisor")
        builder.add_conditional_edges(
            "supervisor",
            _route_after_supervisor,
            {"guardrail": "guardrail", END: END},
        )
        builder.add_conditional_edges(
            "guardrail",
            _route_after_guardrail,
            {
                "direct_tools": "direct_tools",
                "cohort_allocation": "cohort_allocation",
                "trainer_capacity": "trainer_capacity",
                "email_intake": "email_intake",
                "mailbox_reporting": "mailbox_reporting",
                END: END,
            },
        )
        builder.add_edge("direct_tools", "supervisor")
        for name in ("cohort_allocation", "trainer_capacity", "email_intake", "mailbox_reporting"):
            builder.add_edge(name, "supervisor")

        return builder.compile(checkpointer=checkpointer)

    async def _run_direct_tools(self, state: AgentState) -> dict[str, Any]:
        """Execute direct tool calls emitted by Supervisor through Guardrail (parallel for read-only)."""
        caller = CallerContext.model_validate(state["caller"])
        thread_id = str(state["thread_id"])
        request_id = state.get("request_id")
        idempotency_key = state.get("idempotency_key")
        tool_depth = int(state.get("tool_depth", 0))
        max_tool_depth = int(state.get("max_tool_depth", 25))
        calls = list(state.get("pending_tool_calls") or [])
        event_cb = _ctx_event_cb.get()

        collected_outputs = list(state.get("specialist_outputs", []))
        collected_events = list(state.get("tool_events", []))
        collected_cards = list(state.get("cards", []))
        pending_hitl = state.get("pending_hitl")

        bounded_calls = calls[: max(0, max_tool_depth - tool_depth)]
        all_readonly = all(
            not (TOOL_REGISTRY.get(str(c.get("name"))) and TOOL_REGISTRY[str(c.get("name"))].is_mutating)
            for c in bounded_calls
        )

        async def _exec_one(c: dict[str, Any]) -> Any:
            return await guarded_tool_call(
                mcp_client=self._mcp,
                caller=caller,
                tool_name=str(c.get("name", "")),
                arguments=dict(c.get("arguments") or {}),
                thread_id=thread_id,
                idempotency_key=idempotency_key,
                request_id=request_id,
                event_cb=event_cb,
            )

        if all_readonly and len(bounded_calls) > 1:
            results = await asyncio.gather(*(_exec_one(c) for c in bounded_calls))
        else:
            results = []
            for c in bounded_calls:
                res = await _exec_one(c)
                results.append(res)
                if res.error and res.error.code == ToolErrorCode.CONFIRMATION_REQUIRED:
                    break

        tool_depth += len(results)
        for c, result in zip(bounded_calls, results, strict=False):
            tname = str(c.get("name", ""))
            is_hitl_pause = bool(result.error and result.error.code == ToolErrorCode.CONFIRMATION_REQUIRED)
            collected_events.append(
                {
                    "agent": "supervisor",
                    "tool": tname,
                    "ok": True if is_hitl_pause else result.ok,
                    "step_status": "succeeded" if (result.ok or is_hitl_pause) else "failed",
                    "summary": "Waiting for your confirmation" if is_hitl_pause else None,
                    "error": None if is_hitl_pause else (result.error.message if result.error else None),
                }
            )
            if result.cards:
                collected_cards.extend(result.cards)
            collected_outputs.append({"agent": "supervisor", "tool": tname, "result": result.model_dump(mode="json")})
            if is_hitl_pause and result.data:
                pending_hitl = result.data.get("hitl_request")

        return {
            "pending_tool_calls": [],
            "specialist_outputs": collected_outputs,
            "tool_events": collected_events,
            "cards": collected_cards,
            "pending_hitl": pending_hitl,
            "tool_depth": tool_depth,
        }

    def build_graph(self, event_cb: EventCallback | None = None) -> Any:
        if self._checkpointer is None:
            raise RuntimeError("Checkpointer not initialized")
        if self._compiled_graph is None or self._compiled_for_cp_id != id(self._checkpointer):
            self._compiled_graph = self._compile_graph(self._checkpointer)
            self._compiled_for_cp_id = id(self._checkpointer)
        return self._compiled_graph

    async def run_turn(
        self,
        *,
        caller: CallerContext,
        thread_id: str,
        user_message: str,
        history_messages: list[dict[str, Any]],
        request_id: str,
        idempotency_key: str,
        existing_pending_hitl: dict[str, Any] | None = None,
        event_cb: EventCallback | None = None,
    ) -> AgentState:
        graph = self.build_graph(event_cb=event_cb)
        initial_state: AgentState = {
            "caller": caller.model_dump(mode="json"),
            "thread_id": thread_id,
            "request_id": request_id,
            "idempotency_key": idempotency_key,
            "messages": [*history_messages, {"role": "user", "content": user_message}],
            "pending_tool_calls": [],
            "specialist_outputs": [],
            "tool_events": [],
            "cards": [],
            "pending_hitl": None,
            "existing_pending_hitl": existing_pending_hitl,
            "turn_count": 0,
            "tool_depth": 0,
            "max_turns": self._settings.agent_max_turns,
            "max_tool_depth": self._settings.agent_max_tool_depth,
            "final_response": "",
            "error_message": None,
        }
        config = {"configurable": {"thread_id": thread_id}}
        tok = _ctx_event_cb.set(event_cb)
        try:
            final_state: AgentState = await graph.ainvoke(initial_state, config=config)
            return final_state
        finally:
            _ctx_event_cb.reset(tok)


async def chunk_text_for_sse(text: str, chunk_size: int = 24) -> AsyncIterator[str]:
    """Yield clean token chunks for SSE streaming without re-calling LLM."""
    if not text:
        return
    for i in range(0, len(text), chunk_size):
        yield text[i : i + chunk_size]

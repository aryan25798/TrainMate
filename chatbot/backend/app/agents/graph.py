"""Compiled LangGraph 6-agent workflow backed by AsyncPostgresSaver."""

from __future__ import annotations

from collections.abc import AsyncIterator
from functools import partial
from typing import Any

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.graph import END, START, StateGraph

from app.agents.guardrail_node import EventCallback, guardrail_node
from app.agents.specialists import run_specialist
from app.agents.state import AgentState
from app.agents.supervisor import run_supervisor
from app.auth.models import CallerContext
from app.config import Settings
from app.db.pool import DatabaseManager
from app.llm.router import LLMRouter
from app.mcp_server.client import MCPToolClient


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
        self._checkpointer: AsyncPostgresSaver | None = None

    def init_checkpointer(self) -> None:
        """Bind AsyncPostgresSaver to the direct/session PostgreSQL pool (never MemorySaver)."""
        if self._db.direct_pool is None:
            raise RuntimeError("direct_pool must be open before initializing PostgresSaver")
        self._checkpointer = AsyncPostgresSaver(self._db.direct_pool)

    def build_graph(self, event_cb: EventCallback | None = None) -> Any:
        if self._checkpointer is None:
            raise RuntimeError("Checkpointer not initialized")

        async def _supervisor_node(state: AgentState) -> dict[str, Any]:
            return await run_supervisor(state, self._llm)

        async def _specialist_node(agent_name: str, state: AgentState) -> dict[str, Any]:
            return await run_specialist(
                agent_name,
                state,
                llm_router=self._llm,
                mcp_client=self._mcp,
                event_cb=event_cb,
            )

        def _route_after_supervisor(state: AgentState) -> str:
            target = state.get("next_agent", "finish")
            if target in {"cohort_allocation", "trainer_capacity", "email_intake", "mailbox_reporting"}:
                return "guardrail"
            return END

        def _route_after_guardrail(state: AgentState) -> str:
            target = state.get("next_agent", "finish")
            if target in {"cohort_allocation", "trainer_capacity", "email_intake", "mailbox_reporting"}:
                return target
            return END

        builder = StateGraph(AgentState)
        builder.add_node("supervisor", _supervisor_node)
        builder.add_node("guardrail", guardrail_node)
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
                "cohort_allocation": "cohort_allocation",
                "trainer_capacity": "trainer_capacity",
                "email_intake": "email_intake",
                "mailbox_reporting": "mailbox_reporting",
                END: END,
            },
        )
        for name in ("cohort_allocation", "trainer_capacity", "email_intake", "mailbox_reporting"):
            builder.add_edge(name, "supervisor")

        return builder.compile(checkpointer=self._checkpointer)

    async def run_turn(
        self,
        *,
        caller: CallerContext,
        thread_id: str,
        user_message: str,
        history_messages: list[dict[str, Any]],
        request_id: str,
        idempotency_key: str,
        event_cb: EventCallback | None = None,
    ) -> AgentState:
        graph = self.build_graph(event_cb=event_cb)
        initial_state: AgentState = {
            "caller": caller.model_dump(mode="json"),
            "thread_id": thread_id,
            "request_id": request_id,
            "idempotency_key": idempotency_key,
            "messages": [*history_messages, {"role": "user", "content": user_message}],
            "specialist_outputs": [],
            "tool_events": [],
            "cards": [],
            "pending_hitl": None,
            "turn_count": 0,
            "tool_depth": 0,
            "max_turns": self._settings.agent_max_turns,
            "max_tool_depth": self._settings.agent_max_tool_depth,
            "final_response": "",
            "error_message": None,
        }
        config = {"configurable": {"thread_id": thread_id}}
        final_state: AgentState = await graph.ainvoke(initial_state, config=config)
        return final_state


async def chunk_text_for_sse(text: str, chunk_size: int = 24) -> AsyncIterator[str]:
    """Yield clean token chunks for SSE streaming without re-calling LLM."""
    if not text:
        return
    for i in range(0, len(text), chunk_size):
        yield text[i : i + chunk_size]

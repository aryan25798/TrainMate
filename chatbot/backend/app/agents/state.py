"""Typed LangGraph state definition persisted in PostgreSQL checkpoints."""

from __future__ import annotations

from typing import Any, TypedDict


class AgentState(TypedDict, total=False):
    caller: dict[str, Any]
    thread_id: str
    request_id: str
    idempotency_key: str
    messages: list[dict[str, Any]]
    next_agent: str
    routing_reason: str
    pending_tool_calls: list[dict[str, Any]]
    specialist_outputs: list[dict[str, Any]]
    tool_events: list[dict[str, Any]]
    cards: list[dict[str, Any]]
    pending_hitl: dict[str, Any] | None
    existing_pending_hitl: dict[str, Any] | None
    turn_count: int
    tool_depth: int
    max_turns: int
    max_tool_depth: int
    final_response: str
    error_message: str | None
    expects_confirmation_card: bool

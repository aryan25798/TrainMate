"""Per-request performance tracker using ContextVar for stage, LLM, tool, and SQL timings."""

from __future__ import annotations

import time
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

from app.agents.prompts import get_charter_version
from app.observability.logging import get_logger
from app.observability.metrics import SQL_STATEMENTS_PER_REQUEST

logger = get_logger(__name__)


@dataclass(slots=True)
class RequestPerfTracker:
    request_id: str
    route: str
    started_at: float = field(default_factory=time.perf_counter)
    stages_ms: dict[str, float] = field(default_factory=dict)
    llm_calls: list[dict[str, Any]] = field(default_factory=list)
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    sql_count: int = 0
    sql_ms: float = 0.0
    pool_wait_ms: float = 0.0

    def record_stage(self, name: str, elapsed_ms: float) -> None:
        self.stages_ms[name] = round(self.stages_ms.get(name, 0.0) + elapsed_ms, 2)

    def record_llm(
        self,
        *,
        node: str,
        provider: str,
        model: str,
        latency_ms: float,
        prompt_tokens: int,
        completion_tokens: int,
    ) -> None:
        self.llm_calls.append(
            {
                "node": node,
                "provider": provider,
                "model": model,
                "latency_ms": round(latency_ms, 2),
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
            }
        )

    def record_tool(self, *, tool: str, ok: bool, latency_ms: float) -> None:
        self.tool_calls.append({"tool": tool, "ok": ok, "latency_ms": round(latency_ms, 2)})

    def record_sql(self, elapsed_ms: float, count: int = 1) -> None:
        self.sql_count += count
        self.sql_ms += elapsed_ms

    def record_pool_wait(self, elapsed_ms: float) -> None:
        self.pool_wait_ms += elapsed_ms

    def summary(self) -> dict[str, Any]:
        total_ms = round((time.perf_counter() - self.started_at) * 1000.0, 2)
        tokens_in = sum(int(c["prompt_tokens"]) for c in self.llm_calls)
        tokens_out = sum(int(c["completion_tokens"]) for c in self.llm_calls)
        SQL_STATEMENTS_PER_REQUEST.observe(self.sql_count)
        return {
            "request_id": self.request_id,
            "route": self.route,
            "charter_version": get_charter_version(),
            "total_ms": total_ms,
            "stages_ms": self.stages_ms,
            "llm_call_count": len(self.llm_calls),
            "llm_calls": self.llm_calls,
            "tool_call_count": len(self.tool_calls),
            "tool_calls": self.tool_calls,
            "sql_count": self.sql_count,
            "sql_ms": round(self.sql_ms, 2),
            "pool_wait_ms": round(self.pool_wait_ms, 2),
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
        }

    def emit_summary_log(self) -> dict[str, Any]:
        data = self.summary()
        logger.info("request_perf_summary", extra={"extra_data": data})
        return data


ctx_perf: ContextVar[RequestPerfTracker | None] = ContextVar("perf_tracker", default=None)
ctx_perf_node: ContextVar[str] = ContextVar("perf_node", default="unknown")

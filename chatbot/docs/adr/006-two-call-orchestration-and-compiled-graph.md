# ADR-006: Two-Call Orchestration and Startup-Compiled LangGraph

- **Status:** Accepted
- **Date:** 2026-12-19

## Context
Baseline measurements (`docs/perf-baseline.md`) showed that a simple read-only question (`How many unassigned cohorts are there?`) took **11.0–13.9 seconds** and consumed **4 sequential LLM calls** (Supervisor route -> Specialist tool call -> Specialist summary -> Supervisor final synthesis), accounting for **91% of total request latency**. In addition, `AgentOrchestrator.build_graph()` recompiled the `StateGraph` on every turn.

## Decision
1. **Compile LangGraph once at startup**: `AgentOrchestrator.init_checkpointer()` compiles `self._compiled_graph` once during FastAPI lifespan startup and passes per-request SSE callbacks via a `ContextVar`.
2. **Direct Supervisor tool execution for <= 2 LLM calls**: On normal live turns, the Supervisor receives the caller's role-filtered MCP tools directly alongside `finish_response` (plus `route_to_*` for complex multi-domain handoffs):
   - **Call 1**: Supervisor emits tool call(s) -> deterministic Guardrail (`guardrail_node` / `guarded_tool_call`) validates RBAC and executes independent tool calls concurrently via `asyncio.gather`.
   - **Call 2**: Supervisor receives grounded tool results and emits the final response (or presents a pending HITL card directly without another LLM call).
3. **Direct specialist termination**: When a specialist finishes with a grounded summary or `pending_hitl`, it can terminate directly (`END`) instead of paying for a redundant Supervisor synthesis round trip.
4. **Prompt caching & token caps**: Static instructions and tool definitions stay in a byte-identical prefix; conversation history uses a sliding window (`[-10:]`); old tool outputs are compacted; output tokens are capped (`llm_max_output_tokens=1024`).

## Consequences
- Read-only queries drop from **4 LLM calls (~12.5s)** to **2 LLM calls (~3–5s)**.
- Single-step mutations drop from **4 LLM calls** to **2–3 LLM calls**.
- Zero weakening of deterministic RBAC, HITL, or audit logging; all scripted evals remain compatible.

# TrainMate Chatbot Performance Baseline Report

Date: 2026-12-19  
Environment: Local FastAPI (`127.0.0.1`) connected to live Supabase PostgreSQL (`greldskajfizicwgijdw`, `ap-southeast-1`) and live OpenAI (`gpt-4o-mini`).

---

## 1. Hosting & Configuration Facts

| Dimension | Baseline State | Impact |
|---|---|---|
| Render Plan (`render.yaml`) | `plan: free` | Instance sleeps after 15 minutes idle; cold-start wakeups exceed 30s and drop unbuffered requests. |
| API Region (`render.yaml`) | Unset (Render default US-West `oregon`) | Cross-region RTT to Supabase `ap-southeast-1` (~180–250ms per SQL round trip). |
| Database Connection Mode | `app_pool` via Supabase pooler (`6543`/`5432`) without `prepare_threshold=0`; `direct_pool` with `prepare_threshold=0` | `app_pool` risks `DuplicatePreparedStatement` / `InvalidSqlStatementName` under transaction-mode pooling. |
| Workers & Pool Sizes | 1 `uvicorn` worker; `db_pool_min_size=2`, `db_pool_max_size=10` | Single worker; pool size fits Supabase limits. |
| Backend Cold Start | `3004.04 ms` (measured `create_app` + lifespan open) | Contributes 3s+ to cold starts even before first request. |

---

## 2. Measured Baseline Timings (Before Fixes)

| Scenario | Run 1 | Run 2 | p50 | p95 / Max | LLM Calls | Tokens In | Tokens Out | SQL Statements |
|---|---|---|---|---|---|---|---|---|
| **Simple read** (`How many unassigned cohorts are there?`) | 13,888.34 ms | 11,039.28 ms | **12,463.81 ms** | **13,888.34 ms** | **4** | 7,988 | 305 | 1 |
| **Single-record lookup** (`Show details for the first active cohort`) | 10,134.30 ms | 8,245.41 ms | **9,189.86 ms** | **10,134.30 ms** | **4** | 6,813 | 75 | 1 |
| **Bulk update HITL** (`Extend every trainer's end date by 8 months`) | 9,311.64 ms | 12,558.99 ms | **10,935.32 ms** | **12,558.99 ms** | **4** | 8,607 | 231 | 6 |
| **Thread list** (`GET /api/agent/threads?limit=20`) | 295.99–899.58 ms (5 runs) | — | **399.32 ms** | **899.58 ms** | 0 | 0 | 0 | 1 |
| **Empty thread history** (`GET /api/agent/history`) | 350.50–431.92 ms (5 runs) | — | **374.97 ms** | **431.92 ms** | 0 | 0 | 0 | 2 |

### Per-LLM-Call Breakdown (Simple Read, Run 0 = 13,888 ms)
1. Call 1 (Supervisor routing): `4,866.10 ms` (35.0%)
2. Call 2 (Specialist tool selection): `1,491.89 ms` (10.7%)
3. Call 3 (Specialist summary): `2,895.45 ms` (20.8%)
4. Call 4 (Supervisor final synthesis): `3,377.99 ms` (24.3%)
- **Total LLM time**: `12,631.43 ms` (**91.0% of total request time**).

### Top 5 Time Sinks by Share of Total Time
1. **Sequential 4-call LLM round trips (~91% of chat latency)**: Supervisor -> Specialist tool call -> Specialist summary -> Supervisor final synthesis.
2. **Oversized input prompts (~7,000–8,600 tokens per turn)**: Full schemas + instructions sent 4 times per request.
3. **Graph re-compilation per turn**: `build_graph()` compiled `StateGraph` on every `run_turn()` instead of once at startup.
4. **Cross-region DB RTT (~200–400ms per query)**: Render default region vs Supabase `ap-southeast-1`.
5. **Frontend streaming re-renders**: Full `MarkdownContent` re-parse and full message list re-render on every streamed token.

---

## 3. Root Causes of New Chat & Previous Chat Errors

1. **New Chat first-message race (`ChatWorkspace.tsx`)**: `historyQuery` (`useQuery(['history', threadId])`) fired even for newly generated client UUIDs. When it resolved with `messages: []`, its `useEffect` overwrote `messages`, racing with the optimistic user message and active stream.
2. **Missing `prepare_threshold=0` on `app_pool` (`db/pool.py`)**: Risked prepared-statement failures on Supabase transaction-mode pooler.
3. **Unprotected SSE stream & missing proxy headers (`api/routers/agent.py`)**: `_live_stream()` lacked `Cache-Control: no-cache`, `X-Accel-Buffering: no`, `15s` heartbeats, a `started` event, and a top-level `try...except` covering persistence.
4. **Render free-tier sleep (`render.yaml`)**: 15-minute idle sleep caused cold-start timeouts on the first message after idle.

---

## 4. Section 3 Suspected Causes Verdict

| # | Suspected Cause | Verdict | Evidence |
|---|---|---|---|
| 1 | Too many sequential LLM calls (4 per request) | **CONFIRMED** | 4 LLM calls observed on every read, lookup, and bulk update (`12.6s` of `13.9s`). |
| 2 | Guardrail calls an LLM or heavy model used for routing | **RULED OUT (Guardrail)** / **CONFIRMED (Routing)** | Guardrail is pure Python (`0ms`), but Supervisor uses the same model as specialists with full synthesis. |
| 3 | Oversized prompts (7k–8.6k input tokens) | **CONFIRMED** | 7,988 input tokens on a simple count question. |
| 4 | Graph compiled per request | **CONFIRMED** | `build_graph()` called inside `run_turn()`. (Pools/LLM clients already created once at startup). |
| 5 | Blocking calls in async handlers / single worker | **PARTIALLY CONFIRMED** | Async `psycopg` & `AsyncOpenAI` used properly, but only 1 worker configured in `Dockerfile`. |
| 6 | Cross-region DB latency / missing summary columns | **CONFIRMED** | Render region unset vs Supabase `ap-southeast-1`; threads/history `p95` up to `899ms`. |
| 7 | `app_pool` missing `prepare_threshold=0` for transaction pooler | **CONFIRMED** | `direct_pool` had `prepare_threshold=0`, `app_pool` did not. |
| 8 | New chat calls `/history` and races optimistic state | **CONFIRMED** | `ChatWorkspace.tsx` `historyQuery` enabled on fresh local UUIDs. |
| 9 | Render free plan sleeps + proxy buffering | **CONFIRMED** | `render.yaml` has `plan: free` and SSE lacked `X-Accel-Buffering: no` + heartbeats. |
| 10 | Uncaught exceptions in SSE generator persistence | **CONFIRMED** | Final persistence after `await task` was outside `try...except`. |
| 11 | Idempotency key collision across threads | **RULED OUT** | Frontend generates fresh UUID `makeId()` per send; backend scopes key to `(user_id, endpoint, key)`. |
| 12 | History reads LangGraph checkpoints | **RULED OUT** | History already reads `conversation_message`, though lacking dedicated `chat_thread`/`chat_message` `sequence` & preview fields. |
| 13 | Unindexed or N+1 history queries | **RULED OUT** | Single keyset SQL query with `idx_conv_msg_thread_user_id` already in place. |
| 14 | Frontend lacks 10s GET timeout & stale-response guard | **CONFIRMED** | `apiFetch` had no timeout; `historyQuery` lacked `thread_id` response guard. |
| 15 | Every streamed token re-renders all messages & re-parses Markdown | **CONFIRMED** | `ChatWorkspace.tsx` updated `messages` per chunk without `React.memo` or `requestAnimationFrame` batching. |

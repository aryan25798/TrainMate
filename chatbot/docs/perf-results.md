# TrainMate Chatbot — Performance & Reliability Results (Before vs. After)

**Environment:** Local Windows client -> Supabase PostgreSQL (`greldskajfizicwgijdw`, `ap-southeast-1`) + OpenAI `gpt-4o-mini`
**Baseline reference:** [`docs/perf-baseline.md`](./perf-baseline.md)

## 1. End-to-End Benchmark Comparison

| Scenario | Metric | Before (Baseline) | After (Optimized) | Improvement |
| --- | --- | --- | --- | --- |
| **App Cold Start** | Startup (`lifespan` + graph compile) | `3004.04 ms` | `1844.36 ms` | **-38.6%** |
| **Simple Read** (`Show active cohorts`) | Total latency (p50 of 2 runs) | `12463.81 ms` | `5028.18 ms` (`5941.94`, `4114.42`) | **2.48x faster** |
| | LLM calls / turn | `4` | `2` | **-50% LLM round-trips** |
| | Prompt / Completion tokens | `7988 in / 305 out` | `6205 in / 36 out` | **-22.3% in / -88.2% out** |
| | SQL statements | `1` | `1` (`115–128 ms`) | Within budget (`<= 15`) |
| **Single Lookup** (`Capacity of trainer 1`) | Total latency (p50 of 2 runs) | `9189.86 ms` | `8192.46 ms` (`8498.97`, `7885.94`) | **1.12x faster** |
| | LLM calls / turn | `4` | `2–3` | **-25% to -50% LLM calls** |
| | SQL statements | `1` | `1–2` (`53–109 ms`) | Within budget (`<= 15`) |
| **HITL Mutation** (`Cancel cohort 1`) | Total latency (p50 of 2 runs) | `10935.32 ms` | `3955.01 ms` (`4680.65`, `3229.37`) | **2.76x faster** |
| | LLM calls / turn | `4` | `1` | **-75% LLM round-trips** |
| | Prompt / Completion tokens | `8607 in / 231 out` | `3047 in / 24 out` | **-64.6% in / -89.6% out** |
| | SQL statements | `6` | `1` (`51–61 ms`) | **-83.3% SQL queries** |
| **Threads List** (`GET /api/agent/threads`) | p50 (5 runs, remote WAN) | `399.32 ms` (`limit=20`) | `420.40 ms` (`limit=30`) | Flat (~1 WAN RTT) |
| **History Fetch** (`GET /api/agent/history`) | 5 messages (p50, 5 runs) | `374.97 ms` (empty) | `435.52 ms` | Flat (~1 WAN RTT) |
| | 50 messages (p50, 5 runs) | — | `385.88 ms` | Flat (~1 WAN RTT) |
| | 500 messages (p50, 5 runs) | — | `399.19 ms` | **O(1) at 500 msgs** |

> **Note on WAN RTT:** Measurements were executed from a local Windows workstation to Supabase `ap-southeast-1` (~180–220 ms network RTT per DB round-trip). Production `render.yaml` is now pinned to `region: singapore` (co-located with `ap-southeast-1`), eliminating cross-region RTT.

## 2. Root Causes Eliminated

1. **4-Call Multi-Agent Hop Overhead (ADR 006):**
   - Compiled `StateGraph` **once** at startup in `AgentOrchestrator.init_checkpointer()`.
   - Exposed role-permitted MCP tools directly on the Supervisor (`_tools_for_supervisor`), removed `route_to_*` hop prompts for standard requests, and executed independent read-only tool calls in parallel (`asyncio.gather`).
   - Kept static system instructions as a byte-identical prefix and compacted older tool batches (`_compact_outputs`).
2. **Checkpoint Bloat & History Scan Overhead (ADR 007):**
   - Applied migration `007_chat_history_perf_and_indexes.sql` creating dedicated `chatbot.chat_thread` and `chatbot.chat_message` tables with `(thread_id, sequence DESC)` cursor pagination, `ON CONFLICT (id) DO NOTHING` idempotency, `< 32 KB` payload truncation, and `chatbot.prune_old_checkpoints(3)` background pruning.
   - Configured `prepare_threshold=0` on `app_pool` for PgBouncer compatibility.
3. **SSE Stream & Cold-Start Reliability:**
   - Added immediate `started` SSE event, `15s` `: keep-alive` heartbeats, `Cache-Control: no-cache, no-transform`, `X-Accel-Buffering: no`, top-level `try/except` emitting `error` (`request_id`) + `done`, background title generation, `/ready` readiness gate, and event-loop lag metric (`EVENT_LOOP_LAG_SECONDS`).
4. **Frontend Races & Render Jank:**
   - Eliminated spurious `/api/agent/history` calls on newly created local chat UUIDs (`isLocalNewThread`), added `activeThreadRef` stale-response guards when rapidly switching chats, added `ChatMessageRow` (`React.memo`), `requestAnimationFrame` token batching with plain-text streaming until `done`, `10s` `apiFetch` timeout + 1 GET retry, 60s waking-server SSE backoff, `60s` background-paused `unread-count` polling, and hover/focus thread prefetching.

## 3. Frontend Bundle & Verification Summary

| Check | Result | Details |
| --- | --- | --- |
| **Backend Lint (`ruff check app tests`)** | Pass | 0 issues |
| **Backend Typecheck (`mypy --strict app`)** | Pass | 74 source files clean |
| **Backend Test Suites (`pytest` unit, parity, security, llm_eval, load)** | Pass | **65 passed**, 2 skipped (incl. 50-parallel new chats, 5/50/500 history pagination, 20-user load, CI `<= 2` LLM / `<= 15` SQL budget guard, SSE crash resilience) |
| **Frontend Format / Typecheck / Lint** | Pass | Prettier, `tsc --noEmit`, ESLint (`--max-warnings 0`) |
| **Frontend Unit Tests (`vitest run`)** | Pass | **3 passed** |
| **Frontend Production Bundle (`vite build`)** | Pass | `index` `78.69 kB` + `ChatWorkspace` `23.78 kB` gzipped (`102.47 kB` total < `200 kB` budget) |
| **Playwright E2E + Accessibility (`npm run test:e2e`)** | Pass | **18 passed** (incl. 320px–1920px & 200% zoom overflow checks, 1000-thread/1500-msg virtualization, rapid chat-switching race test, new-chat race test, and `axe-core` WCAG 2.2 AA = **0 violations**) |

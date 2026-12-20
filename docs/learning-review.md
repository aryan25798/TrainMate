# TrainMate `learning.md` Cold-Read Review

This report records the two-round cold-read review of [learning.md](../learning.md).
In both rounds, an independent `research` subagent was instructed to read **only `e:\TrainerMate\learning.md`** and answer beginner questions without opening any other repository file.

## Summary

- **Round 1 (15 questions):** 8 full PASS, 7 partial/GAP + 3 confusion notes (including 2 auto-generation parser bugs in `scripts/gen_learning_facts.py`).
- **Round 2 (7 re-verified questions + 3 confusion checks):** **10/10 PASS** (overall **15/15 PASS**).
- **Automated validation after fixes:**
  - `python scripts/gen_learning_facts.py --write learning.md` — exit `0` (`40 tools, 87 endpoints, 20 tables, 45 env vars`).
  - `python scripts/gen_learning_facts.py --check learning.md` — exit `0`.
  - `python scripts/check_learning.py` — exit `0` (`3 verbatim code snippets`, `6 Mermaid diagrams`, `110 glossary terms`).

---

## Round 1 Results (All 15 Questions)

| # | Question Topic | Round 1 Verdict | Summary / Gap Identified |
| --- | --- | --- | --- |
| 1 | Agent & node count and roles | **PASS** | Correctly identified 7 LangGraph nodes: 5 LLM agents (`supervisor`, `cohort_allocation`, `trainer_capacity`, `email_intake`, `mailbox_reporting`) and 2 code-only nodes (`guardrail`, `direct_tools`). |
| 2 | Allocation scoring file, function, and 5 weights | **GAP** | Found `scorer.py` and all 5 weights (`40/20/15/15/10`), but guide did not name `calculate_breakdown()` as the scoring function. |
| 3 | Admin trainer override walkthrough | **GAP** | Found HITL pause and Confirm flow, but guide did not list exact DB mutations (`current_workload`, `public.cohort` columns, 3 notifications). |
| 4 | Why LLM has no direct DB access | **PASS** | Explained MCP/tool execution layer, Pydantic validation, RBAC, HITL, and PostgreSQL RLS. |
| 5 | Local setup from a fresh clone | **GAP** | Omitted `.venv` creation, dependency installation, migrations, and macOS/Linux commands. |
| 6 | Network drop mid-reply & Retry | **GAP** | Explained `ChatRunManager` and auto-reconnect, but did not clarify what manual **Retry** sends (`Idempotency-Key` reuse and `COMPLETED` / `FAILED` / stalled handling). |
| 7 | 3 user roles and enforcement | **PASS** | Correctly listed `ADMIN` (34), `COACH` (20), `TRAINER` (9) and 3-layer enforcement (FastAPI, `ToolExecutor`, PostgreSQL RLS). |
| 8 | Scope charter location, attachment, and drift | **GAP** | Found `scope_charter.md` and `load_agent_prompt()`, but did not state whether a static check prevents copy-pasted charter text elsewhere. |
| 9 | Legacy Spring Boot/Angular vs. chatbot stack | **PASS** | Correctly explained both stacks and shared PostgreSQL database (`public` + `chatbot` schemas). |
| 10 | Tables for threads, messages, HITL, idempotency | **PASS** | Named `chatbot.chat_thread`, `chatbot.chat_message`, `chatbot.hitl_request`, `chatbot.idempotency_key` (and legacy `conversation_*` tables). |
| 11 | Running tests and static checks | **GAP** | Missing explicit working directories for each command group and omitted `tests/integration` + `TEST_DATABASE_URL`. |
| 12 | `DATABASE_URL` vs `DATABASE_DIRECT_URL` | **GAP** | Both appeared in Appendix B.5 and Ch. 11 with identical localhost examples and no explanation of pooled vs direct connections. |
| 13 | Preventing duplicate write transaction aborts | **PASS** | Explained `savepoint(conn)` in `chatbot/backend/app/db/transactions.py`. |
| 14 | Known doc/docstring vs code drifts | **PASS** | Named `server.py:19` (`"23"` vs 40 tools), direct Supervisor execution, and dual history tables. |
| 15 | Adding a new MCP tool & checks | **PASS** | Listed all 6 steps plus `gen_learning_facts.py` and `check_learning.py`. |

### Round 1 Confusion Notes

1. Incomplete local setup & unexplained DB URLs in Chapter 11.
2. Appendix B parser issues: `uvicorn[standard` truncated at the inner `]` by regex in `scripts/gen_learning_facts.py`, and multi-line SQL `CHECK (...)` lines parsed as bogus columns (`outcome (IN ('CREATED',), ) ()`, `status (IN ('PENDING',), ) ()`).
3. Unexplained counts: specialist tool counts summing to `41` across `40` unique tools, and `87` FastAPI routes (dual-mounted `/api` and `/api/v1`).

---

## Corrections Applied

### `e:\TrainerMate\scripts\gen_learning_facts.py`
- Replaced the regex-based `pyproject.toml` dependency parser with Python stdlib `tomllib.load()`.
- Added parenthesis-depth tracking in `_extract_sql_tables()` so multi-line `CHECK (...)` constraint bodies are skipped cleanly.
- Redacted non-example email default values in `Settings` (so `EMAIL_SENDER_ALLOWLIST` outputs `redacted` instead of a personal email).

### `e:\TrainerMate\scripts\check_learning.py`
- Skipped curly-brace balance check for Mermaid `erDiagram` blocks (where `||--o{` uses `{` as ER cardinality syntax).

### `e:\TrainerMate\learning.md`
- **Ch. 3:** Noted there is no separate static check banning copy-pasted charter text elsewhere; consistency relies on `load_agent_prompt()`, backed by `test_autonomy_static_guard.py` and the 440-case `scope_eval` suite.
- **Ch. 4:** Added a note explaining why specialist tool counts sum to `41` across `40` unique tools (shared helper tools like `calculate_date`, while `record_sync_outcome` is direct-only).
- **Ch. 6:** Explicitly named `calculate_breakdown()` (called inside `evaluate_trainer()`) as the 5-criteria scoring function.
- **Ch. 7:** Explained why Appendix B.3 lists `87` FastAPI routes (dual-mounted under `/api` and `/api/v1`). Added the verified manual **Retry** behavior from `ChatWorkspace.tsx` (same `Idempotency-Key`, reuses assistant bubble, replays `COMPLETED`, reclaims `FAILED` or stalled >90s).
- **Ch. 10 (#4):** Added exact `tool_override_trainer` DB mutations verified from `chatbot/backend/app/mcp_server/allocation_tools.py` (`current_workload` -1/+1, `public.cohort` `ADMIN_OVERRIDE` update, 3 notifications, and `chatbot.agent_audit_log`).
- **Ch. 11:** Explained `DATABASE_URL` (pooled runtime connection) vs `DATABASE_DIRECT_URL` (direct unpooled connection for migrations/DDL). Added `.venv` creation, Python/Node dependency installation, SQL migration steps, both Windows PowerShell and macOS/Linux commands, working directories for all test groups, and `tests/integration` with `TEST_DATABASE_URL`.
- **Internal links & snippets:** Fixed snippet line marker `chatbot/backend/app/agents/prompts/__init__.py#L20-L41`, `#environment-variable`, and `#b3-fastapi-endpoints-87-routes`.

---

## Round 2 Verification Results

A fresh `research` subagent read **only `e:\TrainerMate\learning.md`** and re-verified all 7 previously flagged questions plus the 3 confusion checks:

| Item | Topic | Round 2 Verdict |
| --- | --- | --- |
| Q2 | `calculate_breakdown()` & 5 scoring criteria/weights | **PASS** |
| Q3 | `tool_override_trainer` step-by-step DB mutations & notifications | **PASS** |
| Q5 | Fresh-clone local setup (Windows & macOS/Linux, deps, migrations) | **PASS** |
| Q6 | Manual Retry `Idempotency-Key` behavior | **PASS** |
| Q8 | Scope charter location, loader, and consistency model | **PASS** |
| Q11 | Backend/frontend/docs test commands, working dirs, `TEST_DATABASE_URL` | **PASS** |
| Q12 | `DATABASE_URL` vs `DATABASE_DIRECT_URL` | **PASS** |
| C1 | Specialist counts summing to 41 across 40 tools | **PASS** |
| C2 | Dual-mounted `/api` and `/api/v1` explaining 87 routes | **PASS** |
| C3 | Clean Appendix B.4 (`outcome`, `status`) and B.7 (`uvicorn[standard]`) | **PASS** |

*Minor cosmetic note left as a future improvement:* In Appendix B.4, the simple column type formatter prints the first two tokens after the column name (e.g., `VARCHAR(30) NOT`, `BIGSERIAL PRIMARY`). All column names and real types are accurate and no garbled `IN (...)` text remains.

**Final Cold-Read Result: 15/15 PASS.**

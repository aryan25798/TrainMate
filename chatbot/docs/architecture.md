# TrainMate Operations Chatbot — Architecture

## 1. System Context

The chatbot is a self-contained monorepo (`chatbot/`) consisting of:
1. **React + TypeScript + Vite SPA** (`frontend/`): mobile-first enterprise console with SSE streaming, structured cohort/trainer/score cards, and HITL confirmation workflows.
2. **FastAPI Backend & LangGraph Orchestrator** (`backend/app/api`, `backend/app/agents`): JWT authentication, CSRF/rate-limiting/spoof-guard middleware, idempotency control, 6-agent LangGraph graph persisted via `AsyncPostgresSaver`, and LLM router (OpenAI default, Gemini configurable/fallback).
3. **MCP Tool Server** (`backend/app/mcp_server`): official Python `mcp` SDK server exposing 23 strictly typed tools over Streamable HTTP (containerized) or in-process session, enforcing deterministic Guardrail RBAC, HITL proposal creation, RLS transactions, and append-only audit logging.
4. **Shared PostgreSQL (Supabase)**: shares only `public.users`, `public.trainer`, `public.cohort`, `public.notification`; all chatbot-owned state (`simulated_email`, `email_cohort_sync_log`, `agent_audit_log`, `idempotency_key`, `hitl_request`, `conversation_thread`, `conversation_message`, `user_role_grant`, `refresh_token`, `sync_run_lock`, and LangGraph checkpoint tables) lives inside the `chatbot` schema.

```mermaid
flowchart LR
  UI["React SPA (Vite / Nginx)"] -->|"Bearer JWT + Idempotency-Key + SSE"| API["FastAPI API + LangGraph"]
  API -->|"Tool-calling LLM"| LLM["OpenAI / Gemini Router"]
  API -->|"AsyncPostgresSaver"| DB[("Supabase PostgreSQL\nchatbot schema")]
  API -->|"MCP Streamable HTTP\n(Verified CallerContext)"| MCP["MCP Tool Server\n(23 Typed Tools)"]
  MCP -->|"SET LOCAL ROLE chatbot_service\n+ RLS + SELECT FOR UPDATE"| DB2[("Supabase PostgreSQL\npublic + chatbot schemas")]
```

## 2. Three-Layer Authorization & Row-Level Security

Every request is verified at three independent layers:
1. **API & Middleware**: `BodyLimitAndSpoofGuardMiddleware` rejects client-supplied `user_id`, `role`, `trainer_id`, `coach_id` headers/query/body fields. `get_current_caller` verifies JWT signature, expiry, issuer, and audience.
2. **Guardrail & MCP Tool Layer**: `check_tool_role`, `assert_cohort_read_access`, `assert_cohort_write_access`, and `assert_trainer_read_access` enforce the Section 6.2 matrix before any query executes.
3. **PostgreSQL RLS**: `rls_transaction` opens a single transaction, executes `SET LOCAL ROLE chatbot_service` (`NOBYPASSRLS`) and `set_config('app.current_user_id' | 'app.current_role' | 'app.current_trainer_id', ..., true)`. Because `SET LOCAL` is transaction-scoped, settings never leak across pooled connections.

## 3. Six-Agent LangGraph Graph

- **Supervisor**: LLM tool-calling router (`route_to_*`, `finish_response`) — zero regex/keyword routing — and grounded answer synthesizer.
- **RBAC & HITL Guardrail**: validates caller context and intercepts high-impact mutations (`delete_cohort`, `change_cohort_status` to `CANCELLED`, `override_trainer`, `set_trainer_availability`), creating a `chatbot.hitl_request` with expiry and pausing cleanly.
- **Cohort & Allocation**: search, read, create, update (optimistic version lock), status change, delete, automatic allocation, 100-point explanation, reallocation, Admin override.
- **Trainer & Capacity**: scoped trainer search, workload ratio inspection, eligibility scoring, availability window updates.
- **Email Sync & Intake**: unprocessed email listing, duplicate checking, simulated email dispatch, plus the `EmailSyncService` pipeline (per-coach advisory lock -> allowlist + ADMIN check -> LLM structured JSON extraction -> deterministic validation -> duplicate check -> atomic creation + allocation).
- **Mailbox & Reporting**: unread counts, notification listing, mark read, role-scoped live dashboard and allocation summaries.

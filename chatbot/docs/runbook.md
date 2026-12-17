# TrainMate Operations Chatbot — Operations & Alert Runbook

## 1. Supabase & PostgreSQL Connection Guidelines

1. **Direct / Session Pooler vs Transaction Pooler**:
   - `DATABASE_DIRECT_URL` MUST point to Supabase Direct (`db.<ref>.supabase.co:5432`) or Session Pooler (`pooler.supabase.com:5432`), NEVER Transaction Pooler (`6543`). LangGraph `AsyncPostgresSaver` and `SET LOCAL` session variables require session-level state and prepared statement stability.
   - `DATABASE_URL` (`app_pool`) uses `SET LOCAL` inside explicit `BEGIN ... COMMIT` blocks, so it works on Session Pooler (`5432`) and Direct Postgres.
2. **Pool Sizing against Supabase Limits**:
   - Default per-API replica: `DB_POOL_MIN_SIZE=2`, `DB_POOL_MAX_SIZE=10`, plus `direct_pool` `max_size=2` = **12 connections per API replica** (and `10` per MCP replica if separate).
   - On Supabase Free/Pro (60–200 direct / 200+ pooler connections), keep `replicas * 12 <= 0.7 * max_connections` to leave headroom for TrainMate Spring Boot (`HikariCP`) and Flyway/migrations.

## 2. Backup, PITR & Restoration Scope

- Core TrainMate tables (`public.users`, `public.trainer`, `public.cohort`, `public.notification`) remain managed by the primary Supabase project PITR/backup policy.
- Chatbot restoration requires preserving/restoring:
  1. The `chatbot` schema (`simulated_email`, `email_cohort_sync_log`, `agent_audit_log`, `idempotency_key`, `hitl_request`, `conversation_thread`, `conversation_message`, `user_role_grant`, `refresh_token`, `sync_run_lock`).
  2. LangGraph checkpoint tables inside `chatbot` (`checkpoint_migrations`, `checkpoints`, `checkpoint_blobs`, `checkpoint_writes`).
- Always restore `public` and `chatbot` to the same consistent PITR timestamp so foreign keys (`cohort_id`, `user_id`) and HITL/sync logs remain consistent.

## 3. Controlled Migration & Rollback Procedure

1. Take a snapshot / note PITR timestamp before applying schema changes.
2. Apply SQL migrations sequentially (`001_chatbot_schema.sql`, `002_langgraph_checkpoints.sql`, `003_roles_and_rls.sql`) with `ON_ERROR_STOP=1` BEFORE rolling out new API/MCP containers.
3. Verify `SELECT count(*) FROM public.users WHERE password !~ '^\$2[aby]\$';` returns `0`.
4. **Rollback**:
   - Application rollback: redeploy previous immutable container tag (`api`, `mcp`, `frontend`); all `chatbot` schema additions are backwards-compatible additive tables/indexes.
   - Schema rollback: restore to the pre-migration PITR timestamp or apply a targeted forward-fix migration (never drop `chatbot.agent_audit_log` in production).

## 4. Alert Runbooks

### Alert A: HTTP 5xx Error Spike (`rate(tm_chatbot_http_requests_total{status=~"5.."}[5m]) > 0.05`)
1. Inspect structured JSON logs filtered by `level="ERROR"` and `request_id`.
2. Check `/ready` to isolate PostgreSQL connectivity vs LLM provider failure.
3. Check `tm_chatbot_db_retries_total` for serialization/connection storm; if DB pool is saturated, verify no long-running locks (`pg_stat_activity`) and scale replicas or pool size within Supabase limits.

### Alert B: Repeated Authorization Denials (`increase(tm_chatbot_auth_denials_total[5m]) > 20`)
1. Group logs by `layer` (`api_auth`, `api_rbac`, `spoof_header`, `tool_rbac`, `login_bad_credentials`).
2. If `login_bad_credentials` spikes from a single IP or account, verify login rate-limiter (`429`) is engaging and check for credential stuffing.
3. If `spoof_header`/`spoof_body` or `tool_rbac` spikes for an authenticated user, inspect `chatbot.agent_audit_log` for `action_type='TOOL_DENIED'` and revoke affected refresh tokens via `chatbot.refresh_token`.

### Alert C: Workload Reconciliation Mismatch (`tm_chatbot_workload_reconciliation_mismatches > 0`)
1. Query the mismatch query from `app/db/reconciliation.py` to list affected `trainer_id`s, `current_workload`, and `actual_assigned_cohorts`.
2. Compare against `chatbot.agent_audit_log` and TrainMate Spring Boot logs to identify whether a concurrent Spring Boot `COMPLETED` status transition or external SQL edit caused the delta.
3. **Never auto-mutate without a logged reason**: record the root cause and adjust via a controlled administrative SQL transaction if confirmed.

### Alert D: LLM Provider Outage (`rate(tm_chatbot_llm_calls_total{status="error"}[5m]) > 0.2`)
1. Inspect logs for `provider` (`openai` or `gemini`) and error type (timeout, 429 rate limit, 5xx).
2. Verify whether `LLM_FALLBACK_PROVIDER` is configured and healthy.
3. If primary provider is degraded, switch `LLM_PROVIDER=gemini` (or `openai`) in environment config and rolling-restart `api` replicas. Deterministic read endpoints (`/api/cohorts`, `/api/trainers`, `/api/notifications`, `/api/coach/emails`) remain fully operational during LLM outages.

"""Prometheus metrics for API, tools, HITL, email sync, LLM, DB, and reconciliation."""

from __future__ import annotations

from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest

HTTP_REQUESTS_TOTAL = Counter(
    "tm_chatbot_http_requests_total",
    "Total HTTP requests",
    ["method", "route", "status"],
)
HTTP_REQUEST_LATENCY = Histogram(
    "tm_chatbot_http_request_latency_seconds",
    "HTTP request latency",
    ["method", "route"],
)
TOOL_CALLS_TOTAL = Counter(
    "tm_chatbot_tool_calls_total",
    "MCP tool calls",
    ["tool", "status"],
)
HITL_DECISIONS_TOTAL = Counter(
    "tm_chatbot_hitl_decisions_total",
    "HITL approval/rejection decisions",
    ["action", "decision"],
)
DUPLICATES_BLOCKED_TOTAL = Counter(
    "tm_chatbot_duplicates_blocked_total",
    "Duplicate cohorts/emails blocked",
    ["reason"],
)
EMAIL_SYNC_OUTCOMES_TOTAL = Counter(
    "tm_chatbot_email_sync_outcomes_total",
    "Email intake sync outcomes",
    ["outcome"],
)
LLM_CALLS_TOTAL = Counter(
    "tm_chatbot_llm_calls_total",
    "LLM calls",
    ["provider", "model", "status"],
)
LLM_TOKENS_TOTAL = Counter(
    "tm_chatbot_llm_tokens_total",
    "LLM tokens consumed",
    ["provider", "kind"],
)
LLM_LATENCY = Histogram(
    "tm_chatbot_llm_latency_seconds",
    "LLM call latency",
    ["provider"],
)
DB_RETRIES_TOTAL = Counter(
    "tm_chatbot_db_retries_total",
    "Database transient error retries",
    ["sqlstate"],
)
WORKLOAD_DRIFT_GAUGE = Gauge(
    "tm_chatbot_workload_reconciliation_mismatches",
    "Count of trainers whose current_workload differs from active assigned cohort count",
)
AUTH_DENIALS_TOTAL = Counter(
    "tm_chatbot_auth_denials_total",
    "Authorization denials across API/Guardrail/Tool",
    ["layer"],
)
EVENT_LOOP_LAG_SECONDS = Gauge(
    "tm_chatbot_event_loop_lag_seconds",
    "Observed asyncio event loop scheduling lag in seconds",
)
DB_POOL_WAIT_SECONDS = Histogram(
    "tm_chatbot_db_pool_wait_seconds",
    "Time spent waiting to acquire a connection from the database pool",
)
DB_POOL_IN_USE = Gauge(
    "tm_chatbot_db_pool_in_use",
    "Number of database pool connections currently in use",
    ["pool"],
)
SQL_STATEMENTS_PER_REQUEST = Histogram(
    "tm_chatbot_sql_statements_per_request",
    "SQL statements executed per request",
    buckets=(1, 3, 5, 10, 15, 25, 40, 60, 100),
)
SCOPE_DIRECT_REPLIES_TOTAL = Counter(
    "tm_chatbot_scope_direct_replies_total",
    "Direct replies emitted via reply_to_user without calling operational tools",
    ["role", "charter_version", "provider"],
)
SCOPE_LEAKAGE_RATE = Gauge(
    "tm_chatbot_scope_leakage_rate",
    "Sampled share of off-topic messages answered instead of declined",
)
SCOPE_FALSE_REFUSAL_RATE = Gauge(
    "tm_chatbot_scope_false_refusal_rate",
    "Sampled share of in-scope messages declined or deflected",
)
SCOPE_CLARIFICATIONS_PER_CONV = Gauge(
    "tm_chatbot_scope_clarifications_per_conv",
    "Sampled average clarifying questions per conversation",
)
SCOPE_THUMBS_DOWN_RATE = Gauge(
    "tm_chatbot_scope_thumbs_down_rate",
    "Sampled thumbs-down feedback rate",
)
SCOPE_ALERT_ACTIVE = Gauge(
    "tm_chatbot_scope_alert_active",
    "1 when a scope quality alert threshold is breached, 0 otherwise",
    ["alert_type"],
)
BULK_REQUESTS_TOTAL = Counter(
    "tm_chatbot_bulk_requests_total",
    "Bulk operation proposals and executions by operation and status",
    ["operation", "status"],
)
WRONG_TARGET_BLOCKED_TOTAL = Counter(
    "tm_chatbot_wrong_target_blocked_total",
    "Confirmation cards blocked because proposed target mismatched last explicit referent",
    ["entity"],
)
BULK_CARD_BUILD_SECONDS = Histogram(
    "tm_chatbot_bulk_card_build_seconds",
    "Latency to build a bulk confirmation card",
    buckets=(0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0),
)


def render_metrics() -> tuple[bytes, str]:
    """Return Prometheus exposition bytes and content type."""
    return generate_latest(), CONTENT_TYPE_LATEST

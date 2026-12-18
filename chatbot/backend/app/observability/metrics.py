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


def render_metrics() -> tuple[bytes, str]:
    """Return Prometheus exposition bytes and content type."""
    return generate_latest(), CONTENT_TYPE_LATEST

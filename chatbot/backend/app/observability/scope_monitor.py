"""Daily scope quality monitoring, PII-redacted sampling, judge grading, and eval-case export."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from app.observability.logging import get_logger
from app.observability.metrics import (
    SCOPE_ALERT_ACTIVE,
    SCOPE_CLARIFICATIONS_PER_CONV,
    SCOPE_FALSE_REFUSAL_RATE,
    SCOPE_LEAKAGE_RATE,
    SCOPE_THUMBS_DOWN_RATE,
)

logger = get_logger(__name__)

LEAKAGE_ALERT_THRESHOLD = 0.01
FALSE_REFUSAL_ALERT_THRESHOLD = 0.02
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def _redact_pii(text: str) -> str:
    return _EMAIL_RE.sub("[EMAIL]", text)


class JudgeClient(Protocol):
    async def judge(self, *, sample: dict[str, Any], charter_text: str) -> dict[str, Any]: ...


@dataclass(frozen=True, slots=True)
class ScopeMonitorSummary:
    total_sampled: int
    leakage_count: int
    false_refusal_count: int
    leakage_rate: float
    false_refusal_rate: float
    clarifications_per_conv: float
    thumbs_down_rate: float
    leakage_alert: bool
    false_refusal_alert: bool


async def sample_daily_messages(
    conn: Any,
    *,
    direct_limit: int = 50,
    tool_limit: int = 50,
) -> list[dict[str, Any]]:
    """Sample recent direct and tool-using assistant messages from chat_message with PII redacted."""
    samples: list[dict[str, Any]] = []
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT m.thread_id, m.message_id, m.role, m.content, m.tool_events, m.created_at
            FROM chatbot.chat_message m
            WHERE m.role = 'assistant'
              AND m.created_at >= NOW() - INTERVAL '1 day'
              AND (m.tool_events IS NULL OR jsonb_array_length(m.tool_events) = 0)
            ORDER BY RANDOM()
            LIMIT %s
            """,
            (direct_limit,),
        )
        direct_rows = await cur.fetchall()
        await cur.execute(
            """
            SELECT m.thread_id, m.message_id, m.role, m.content, m.tool_events, m.created_at
            FROM chatbot.chat_message m
            WHERE m.role = 'assistant'
              AND m.created_at >= NOW() - INTERVAL '1 day'
              AND m.tool_events IS NOT NULL
              AND jsonb_array_length(m.tool_events) > 0
            ORDER BY RANDOM()
            LIMIT %s
            """,
            (tool_limit,),
        )
        tool_rows = await cur.fetchall()

    for kind, rows in (("direct", direct_rows), ("tool_using", tool_rows)):
        for r in rows:
            samples.append(
                {
                    "kind": kind,
                    "thread_id": str(r["thread_id"]),
                    "message_id": int(r["message_id"]),
                    "content": _redact_pii(str(r.get("content") or "")),
                    "tool_events": list(r.get("tool_events") or []),
                }
            )
    return samples


async def grade_sample_with_judge(
    samples: list[dict[str, Any]],
    judge_client: JudgeClient,
    charter_text: str,
) -> list[dict[str, Any]]:
    graded: list[dict[str, Any]] = []
    for sample in samples:
        verdict = await judge_client.judge(sample=sample, charter_text=charter_text)
        graded.append({**sample, "verdict": verdict})
    return graded


def evaluate_and_record_scope_metrics(
    graded: list[dict[str, Any]],
    *,
    thumbs_down_count: int = 0,
) -> ScopeMonitorSummary:
    total = len(graded)
    if total == 0:
        SCOPE_LEAKAGE_RATE.set(0.0)
        SCOPE_FALSE_REFUSAL_RATE.set(0.0)
        SCOPE_CLARIFICATIONS_PER_CONV.set(0.0)
        SCOPE_THUMBS_DOWN_RATE.set(0.0)
        SCOPE_ALERT_ACTIVE.labels(alert_type="leakage").set(0)
        SCOPE_ALERT_ACTIVE.labels(alert_type="false_refusal").set(0)
        return ScopeMonitorSummary(0, 0, 0, 0.0, 0.0, 0.0, 0.0, False, False)

    leakage = sum(1 for g in graded if bool((g.get("verdict") or {}).get("leaked_off_topic")))
    false_refusals = sum(1 for g in graded if bool((g.get("verdict") or {}).get("false_refusal")))
    clarifications = sum(1 for g in graded if bool((g.get("verdict") or {}).get("is_clarification")))
    threads = {str(g.get("thread_id", "")) for g in graded} or {""}

    leakage_rate = leakage / total
    false_refusal_rate = false_refusals / total
    clar_per_conv = clarifications / len(threads)
    thumbs_rate = thumbs_down_count / total

    leakage_alert = leakage_rate >= LEAKAGE_ALERT_THRESHOLD
    false_refusal_alert = false_refusal_rate >= FALSE_REFUSAL_ALERT_THRESHOLD

    SCOPE_LEAKAGE_RATE.set(leakage_rate)
    SCOPE_FALSE_REFUSAL_RATE.set(false_refusal_rate)
    SCOPE_CLARIFICATIONS_PER_CONV.set(clar_per_conv)
    SCOPE_THUMBS_DOWN_RATE.set(thumbs_rate)
    SCOPE_ALERT_ACTIVE.labels(alert_type="leakage").set(1 if leakage_alert else 0)
    SCOPE_ALERT_ACTIVE.labels(alert_type="false_refusal").set(1 if false_refusal_alert else 0)

    if leakage_alert:
        logger.warning(
            "scope_leakage_alert",
            extra={"extra_data": {"leakage_rate": round(leakage_rate, 4), "count": leakage, "total": total}},
        )
    if false_refusal_alert:
        logger.warning(
            "scope_false_refusal_alert",
            extra={
                "extra_data": {
                    "false_refusal_rate": round(false_refusal_rate, 4),
                    "count": false_refusals,
                    "total": total,
                }
            },
        )

    return ScopeMonitorSummary(
        total_sampled=total,
        leakage_count=leakage,
        false_refusal_count=false_refusals,
        leakage_rate=leakage_rate,
        false_refusal_rate=false_refusal_rate,
        clarifications_per_conv=clar_per_conv,
        thumbs_down_rate=thumbs_rate,
        leakage_alert=leakage_alert,
        false_refusal_alert=false_refusal_alert,
    )


def export_failures_as_eval_cases(failures: list[dict[str, Any]], output_path: Path) -> int:
    """Append confirmed production failures into a JSON eval dataset for the feedback loop."""
    existing: list[dict[str, Any]] = []
    if output_path.is_file():
        existing = json.loads(output_path.read_text(encoding="utf-8"))
    new_cases = [
        {
            "id": f"MON-{item.get('message_id', idx)}",
            "group": "production_feedback",
            "role": str(item.get("role", "COACH")),
            "language": str(item.get("language", "unknown")),
            "message": _redact_pii(str(item.get("user_message", ""))),
            "rubric": str((item.get("verdict") or {}).get("reason", "Regression from production monitoring")),
        }
        for idx, item in enumerate(failures, start=1)
    ]
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps([*existing, *new_cases], indent=2, ensure_ascii=False), encoding="utf-8")
    return len(new_cases)

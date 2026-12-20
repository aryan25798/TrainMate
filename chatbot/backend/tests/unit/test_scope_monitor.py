"""Unit tests for daily scope monitoring metrics, alerting, PII redaction, and feedback export."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from app.observability.scope_monitor import (
    evaluate_and_record_scope_metrics,
    export_failures_as_eval_cases,
    grade_sample_with_judge,
)


class _FakeJudge:
    async def judge(self, *, sample: dict[str, Any], charter_text: str) -> dict[str, Any]:
        return {
            "leaked_off_topic": sample.get("id") == "s1",
            "false_refusal": sample.get("id") == "s2",
            "is_clarification": sample.get("id") == "s3",
            "reason": "mock verdict",
        }


@pytest.mark.unit
async def test_scope_monitor_alerts_and_metrics() -> None:
    samples = [
        {"id": "s1", "thread_id": "t1", "content": "Paris is the capital of France"},
        {"id": "s2", "thread_id": "t2", "content": "Cannot help with cohorts"},
        {"id": "s3", "thread_id": "t2", "content": "Which cohort do you mean?"},
    ]
    graded = await grade_sample_with_judge(samples, _FakeJudge(), "charter text")
    summary = evaluate_and_record_scope_metrics(graded, thumbs_down_count=1)
    assert summary.total_sampled == 3
    assert summary.leakage_count == 1
    assert summary.false_refusal_count == 1
    assert summary.leakage_alert is True
    assert summary.false_refusal_alert is True
    assert round(summary.clarifications_per_conv, 2) == 0.5
    assert round(summary.thumbs_down_rate, 2) == 0.33


@pytest.mark.unit
def test_export_failures_redacts_emails(tmp_path: Path) -> None:
    out_file = tmp_path / "feedback.json"
    count = export_failures_as_eval_cases(
        [
            {
                "message_id": 42,
                "role": "COACH",
                "user_message": "Email alice.smith@cognizant.com about pizza recipe",
                "verdict": {"reason": "Answered recipe"},
            }
        ],
        out_file,
    )
    assert count == 1
    data = json.loads(out_file.read_text(encoding="utf-8"))
    assert "alice.smith@cognizant.com" not in data[0]["message"]
    assert "[EMAIL]" in data[0]["message"]

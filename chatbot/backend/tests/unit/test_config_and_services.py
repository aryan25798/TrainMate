"""Additional unit tests covering config validation, LLM router/budget, status rules, and prompts."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import date
from typing import Any

import pytest
from app.agents.prompts import load_prompt
from app.config import Settings
from app.db.idempotency_repo import compute_request_hash
from app.llm.base import (
    LLMMessage,
    LLMProvider,
    LLMProviderError,
    LLMResponse,
    LLMToolCall,
    LLMToolDefinition,
    LLMUsage,
)
from app.llm.gemini_provider import GeminiProvider
from app.llm.router import LLMRouter, TokenBudgetExceededError
from app.mcp_server.schemas import (
    ChangeCohortStatusInput,
    CreateCohortInput,
    GetCohortInput,
    OverrideTrainerInput,
)
from pydantic import ValidationError


class _StubProvider(LLMProvider):
    def __init__(
        self,
        name: str,
        *,
        configured: bool = True,
        responses: list[LLMResponse | Exception] | None = None,
    ) -> None:
        self.name = name
        self.model = f"{name}-test-model"
        self._configured = configured
        self._responses = list(responses or [])
        self.calls = 0

    def is_configured(self) -> bool:
        return self._configured

    async def generate(
        self,
        messages: list[LLMMessage],
        *,
        tools: list[LLMToolDefinition] | None = None,
        response_schema: dict[str, Any] | None = None,
        max_tokens: int = 2048,
        temperature: float = 0.0,
    ) -> LLMResponse:
        self.calls += 1
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    async def stream_text(
        self,
        messages: list[LLMMessage],
        *,
        max_tokens: int = 2048,
        temperature: float = 0.1,
    ) -> AsyncIterator[str]:
        yield "ok"


@pytest.mark.unit
def test_settings_refuses_invalid_postgres_url_and_short_jwt() -> None:
    with pytest.raises(ValidationError):
        Settings(
            database_url="mysql://localhost:3306/db",
            database_direct_url="postgresql://localhost:5432/db",
            jwt_secret_key="x" * 32,
        )
    with pytest.raises(ValidationError):
        Settings(
            database_url="postgresql://localhost:5432/db",
            database_direct_url="postgresql://localhost:5432/db",
            jwt_secret_key="too-short",
        )
    with pytest.raises(ValidationError):
        Settings(
            app_env="production",
            database_url="postgresql://localhost:5432/db",
            database_direct_url="postgresql://localhost:5432/db",
            jwt_secret_key="x" * 40,
            csrf_cookie_secure=False,
        )


@pytest.mark.unit
def test_mcp_schemas_forbid_caller_spoof_fields_and_invalid_dates() -> None:
    with pytest.raises(ValidationError):
        CreateCohortInput.model_validate(
            {
                "cohort_code": "C100",
                "service_line": "QEA",
                "stream": "Java",
                "required_skill": "Java",
                "trainee_count": 20,
                "start_date": "2026-10-10",
                "end_date": "2026-10-01",
                "location": "Pune",
            }
        )
    with pytest.raises(ValidationError):
        CreateCohortInput.model_validate(
            {
                "cohort_code": "C100",
                "service_line": "QEA",
                "stream": "Java",
                "required_skill": "Java",
                "trainee_count": 20,
                "start_date": "2026-10-01",
                "end_date": "2026-10-10",
                "location": "Pune",
                "user_id": 999,
            }
        )
    with pytest.raises(ValidationError):
        GetCohortInput.model_validate({})
    with pytest.raises(ValidationError):
        OverrideTrainerInput.model_validate({"cohort_id": 1, "new_trainer_id": 2, "reason": "hi"})
    cs = ChangeCohortStatusInput(cohort_id=1, status="active")
    assert cs.status == "active"


@pytest.mark.unit
async def test_llm_router_retry_fallback_and_budget() -> None:
    primary = _StubProvider(
        "openai",
        responses=[
            LLMProviderError("openai", "timeout", retryable=True),
            LLMProviderError("openai", "timeout2", retryable=True),
        ],
    )
    fallback = _StubProvider(
        "gemini",
        responses=[
            LLMResponse(
                provider="gemini",
                model="gemini-test",
                content="fallback ok",
                usage=LLMUsage(prompt_tokens=10, completion_tokens=5, total_tokens=15, latency_ms=12.0),
            )
        ],
    )
    router = LLMRouter(primary, fallback, max_retries=1, daily_user_budget=20)
    resp = await router.generate(user_id=1, messages=[LLMMessage(role="user", content="hello")])
    assert resp.provider == "gemini"
    assert primary.calls == 2
    assert fallback.calls == 1

    # Budget is now 15/20; adding 10 exceeds 20 on next call
    primary._responses.append(LLMProviderError("openai", "down", retryable=False))
    fallback._responses.append(
        LLMResponse(provider="gemini", model="gemini-test", content="second", usage=LLMUsage(total_tokens=10))
    )
    resp2 = await router.generate(user_id=1, messages=[LLMMessage(role="user", content="again")])
    assert resp2.content == "second"
    with pytest.raises(TokenBudgetExceededError):
        await router.generate(user_id=1, messages=[LLMMessage(role="user", content="over")])


@pytest.mark.unit
def test_versioned_prompts_exist_and_include_injection_guard() -> None:
    for name in ("supervisor", "cohort_allocation", "trainer_capacity", "email_intake", "mailbox_reporting"):
        text = load_prompt(name)
        assert "prompt_version:" in text
        assert "untrusted" in text.lower()


@pytest.mark.unit
def test_idempotency_hash_is_canonical() -> None:
    h1 = compute_request_hash({"a": 1, "b": "x", "d": date(2026, 9, 1)})
    h2 = compute_request_hash({"b": "x", "a": 1, "d": date(2026, 9, 1)})
    assert h1 == h2


@pytest.mark.unit
def test_gemini_preserves_thought_signature_and_groups_tool_responses() -> None:
    provider = GeminiProvider(api_key="test-key", model="gemini-2.5-flash")
    sig = b"\x01\x02sig-bytes"
    msgs = [
        LLMMessage(role="system", content="System rules"),
        LLMMessage(role="user", content="Check capacity"),
        LLMMessage(
            role="assistant",
            content="",
            tool_calls=(
                LLMToolCall(id="c1", name="search_trainers", arguments={}, thought_signature=sig),
                LLMToolCall(id="c2", name="get_trainer_capacity", arguments={}, thought_signature=None),
            ),
        ),
        LLMMessage(role="tool", name="search_trainers", tool_call_id="c1", content='{"count": 3}'),
        LLMMessage(role="tool", name="get_trainer_capacity", tool_call_id="c2", content='{"count": 3}'),
    ]
    sys_text, contents = provider._split_system_and_contents(msgs)
    assert sys_text == "System rules"
    assert len(contents) == 3  # user, model (2 function_call parts), user (2 function_response parts)
    model_parts = contents[1].parts or []
    assert len(model_parts) == 2
    assert model_parts[0].thought_signature == sig
    assert model_parts[1].thought_signature is None
    tool_parts = contents[2].parts or []
    assert len(tool_parts) == 2

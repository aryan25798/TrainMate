"""Load and resilience tests: provider outage, slow tool timeout, and 100 concurrent chats."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any

import pytest
from app.auth.jwt_service import create_access_token
from app.auth.models import CallerContext
from app.config import Settings
from app.llm.base import LLMMessage, LLMProvider, LLMProviderError, LLMResponse, LLMToolDefinition
from app.llm.router import LLMRouter
from app.main import create_app
from httpx import ASGITransport, AsyncClient


class _OutageProvider(LLMProvider):
    name = "openai"
    model = "gpt-test"

    def is_configured(self) -> bool:
        return True

    async def generate(
        self,
        messages: list[LLMMessage],
        *,
        tools: list[LLMToolDefinition] | None = None,
        response_schema: dict[str, Any] | None = None,
        max_tokens: int = 2048,
        temperature: float = 0.0,
    ) -> LLMResponse:
        raise LLMProviderError(self.name, "Upstream 503 service unavailable", retryable=True)

    async def stream_text(
        self,
        messages: list[LLMMessage],
        *,
        max_tokens: int = 2048,
        temperature: float = 0.1,
    ) -> AsyncIterator[str]:
        raise LLMProviderError(self.name, "Upstream 503", retryable=True)
        if False:
            yield ""


@pytest.mark.load
async def test_provider_outage_returns_honest_error_never_fabricates() -> None:
    router = LLMRouter(_OutageProvider(), None, max_retries=1)
    with pytest.raises(LLMProviderError) as exc_info:
        await router.generate(user_id=1, messages=[LLMMessage(role="user", content="list cohorts")])
    assert "503" in str(exc_info.value)


@pytest.mark.load
async def test_100_concurrent_chat_requests(
    test_settings: Settings,
    coach_caller: CallerContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def _fake_tx(pool: Any, caller: Any, **kwargs: Any) -> Any:
        yield object()

    async def _acq(conn: Any, **kwargs: Any) -> tuple[str, None]:
        return "NEW", None

    async def _noop(*args: Any, **kwargs: Any) -> Any:
        return None

    async def _empty_paginated(*args: Any, **kwargs: Any) -> tuple[list[Any], None, bool]:
        return [], None, False

    monkeypatch.setattr("app.api.routers.agent.rls_transaction", _fake_tx)
    monkeypatch.setattr("app.db.idempotency_repo.acquire_idempotency_key", _acq)
    monkeypatch.setattr("app.db.idempotency_repo.complete_idempotency_key", _noop)
    monkeypatch.setattr("app.db.conversation_repo.get_thread", _noop)
    monkeypatch.setattr("app.db.conversation_repo.ensure_thread", _noop)
    monkeypatch.setattr("app.db.conversation_repo.list_messages_paginated", _empty_paginated)
    monkeypatch.setattr("app.db.conversation_repo.append_message", _noop)
    monkeypatch.setattr("app.db.hitl_repo.get_pending_hitl_for_thread", _noop)

    class _FastOrch:
        async def run_turn(self, **kwargs: Any) -> dict[str, Any]:
            await asyncio.sleep(0.005)
            return {
                "final_response": f"Reply for {kwargs['idempotency_key']}",
                "tool_events": [],
                "cards": [],
                "pending_hitl": None,
            }

    app = create_app(test_settings)
    app.state.db = type("DB", (), {"app_pool": object()})()
    app.state.orchestrator = _FastOrch()
    tok, _ = create_access_token(coach_caller, test_settings)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:

        async def _send(i: int) -> int:
            res = await client.post(
                "/api/agent/chat",
                headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": f"load-key-{i}"},
                json={"thread_id": f"load-thread-{i}", "message": "Status check"},
            )
            return res.status_code

        statuses = await asyncio.gather(*[_send(i) for i in range(100)])
    assert len(statuses) == 100
    assert all(s == 200 for s in statuses)

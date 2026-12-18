"""LLM router with retries, exponential backoff, fallback provider, and per-user token budgets."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

from app.config import Settings
from app.llm.base import (
    LLMMessage,
    LLMProvider,
    LLMProviderError,
    LLMResponse,
    LLMToolDefinition,
)
from app.llm.gemini_provider import GeminiProvider
from app.llm.openai_provider import OpenAIProvider
from app.observability.logging import get_logger
from app.observability.metrics import LLM_CALLS_TOTAL, LLM_LATENCY, LLM_TOKENS_TOTAL
from app.observability.perf import ctx_perf, ctx_perf_node

logger = get_logger(__name__)


class TokenBudgetExceededError(Exception):
    """Raised when a user or request exceeds configured LLM token budget."""


class DailyUserBudgetTracker:
    """Tracks per-user daily token consumption."""

    def __init__(self, daily_limit: int) -> None:
        self._daily_limit = daily_limit
        self._usage: dict[tuple[int, str], int] = defaultdict(int)
        self._lock = asyncio.Lock()

    async def check_remaining(self, user_id: int) -> int:
        day_key = datetime.now(UTC).strftime("%Y-%m-%d")
        async with self._lock:
            used = self._usage[(user_id, day_key)]
            if used >= self._daily_limit:
                raise TokenBudgetExceededError(
                    "Daily LLM token budget exceeded for your account. Please retry tomorrow or contact an Admin."
                )
            return self._daily_limit - used

    async def record(self, user_id: int, tokens: int) -> None:
        day_key = datetime.now(UTC).strftime("%Y-%m-%d")
        async with self._lock:
            self._usage[(user_id, day_key)] += max(0, tokens)


class LLMRouter:
    """Provider-agnostic LLM router with bounded retries, fallback, and observability."""

    def __init__(
        self,
        primary: LLMProvider,
        fallback: LLMProvider | None,
        *,
        max_retries: int = 2,
        max_tokens_per_request: int = 4096,
        daily_user_budget: int = 200000,
    ) -> None:
        self.primary = primary
        self.fallback = fallback
        self._max_retries = max_retries
        self._max_tokens_per_request = max_tokens_per_request
        self._budget = DailyUserBudgetTracker(daily_user_budget)

    @classmethod
    def from_settings(cls, settings: Settings) -> LLMRouter:
        providers: dict[str, LLMProvider] = {
            "openai": OpenAIProvider(
                api_key=settings.openai_api_key,
                model=settings.openai_model,
                timeout_seconds=settings.llm_timeout_seconds,
            ),
            "gemini": GeminiProvider(
                api_key=settings.gemini_api_key,
                model=settings.gemini_model,
                timeout_seconds=settings.llm_timeout_seconds,
            ),
        }
        primary = providers[settings.llm_provider]
        fallback = providers.get(settings.llm_fallback_provider) if settings.llm_fallback_provider else None
        if fallback is primary:
            fallback = None
        return cls(
            primary=primary,
            fallback=fallback,
            max_retries=settings.llm_max_retries,
            max_tokens_per_request=settings.llm_max_tokens_per_request,
            daily_user_budget=settings.llm_daily_user_token_budget,
        )

    def is_configured(self) -> bool:
        return self.primary.is_configured() or (self.fallback is not None and self.fallback.is_configured())

    async def generate(
        self,
        *,
        user_id: int,
        messages: list[LLMMessage],
        tools: list[LLMToolDefinition] | None = None,
        response_schema: dict[str, Any] | None = None,
        max_tokens: int | None = None,
        temperature: float = 0.0,
    ) -> LLMResponse:
        await self._budget.check_remaining(user_id)
        bounded_max = min(max_tokens or self._max_tokens_per_request, self._max_tokens_per_request)

        providers = [self.primary]
        if self.fallback is not None and self.fallback.is_configured():
            providers.append(self.fallback)

        last_err: LLMProviderError | None = None
        for provider in providers:
            if not provider.is_configured():
                continue
            for attempt in range(self._max_retries + 1):
                try:
                    resp = await provider.generate(
                        messages,
                        tools=tools,
                        response_schema=response_schema,
                        max_tokens=bounded_max,
                        temperature=temperature,
                    )
                    LLM_CALLS_TOTAL.labels(provider=resp.provider, model=resp.model, status="ok").inc()
                    LLM_LATENCY.labels(provider=resp.provider).observe(resp.usage.latency_ms / 1000.0)
                    LLM_TOKENS_TOTAL.labels(provider=resp.provider, kind="prompt").inc(resp.usage.prompt_tokens)
                    LLM_TOKENS_TOTAL.labels(provider=resp.provider, kind="completion").inc(resp.usage.completion_tokens)
                    await self._budget.record(user_id, resp.usage.total_tokens)
                    perf = ctx_perf.get()
                    if perf is not None:
                        perf.record_llm(
                            node=ctx_perf_node.get(),
                            provider=resp.provider,
                            model=resp.model,
                            latency_ms=resp.usage.latency_ms,
                            prompt_tokens=resp.usage.prompt_tokens,
                            completion_tokens=resp.usage.completion_tokens,
                        )
                    logger.info(
                        "LLM call completed",
                        extra={
                            "provider": resp.provider,
                            "latency_ms": round(resp.usage.latency_ms, 2),
                            "extra_data": {
                                "model": resp.model,
                                "prompt_tokens": resp.usage.prompt_tokens,
                                "completion_tokens": resp.usage.completion_tokens,
                            },
                        },
                    )
                    return resp
                except LLMProviderError as exc:
                    last_err = exc
                    LLM_CALLS_TOTAL.labels(provider=provider.name, model=provider.model, status="error").inc()
                    if not exc.retryable or attempt >= self._max_retries:
                        break
                    await asyncio.sleep(min(0.4 * (2**attempt), 3.0))

        if last_err is not None:
            raise last_err
        raise LLMProviderError(self.primary.name, "No LLM provider is configured", retryable=False)

    async def stream_text(
        self,
        *,
        user_id: int,
        messages: list[LLMMessage],
        max_tokens: int | None = None,
        temperature: float = 0.1,
    ) -> AsyncIterator[str]:
        await self._budget.check_remaining(user_id)
        bounded_max = min(max_tokens or self._max_tokens_per_request, self._max_tokens_per_request)
        provider = self.primary if self.primary.is_configured() else self.fallback
        if provider is None or not provider.is_configured():
            raise LLMProviderError(self.primary.name, "No LLM provider is configured", retryable=False)

        emitted = False
        try:
            async for chunk in provider.stream_text(messages, max_tokens=bounded_max, temperature=temperature):
                emitted = True
                yield chunk
        except LLMProviderError:
            if (
                not emitted
                and self.fallback is not None
                and self.fallback is not provider
                and self.fallback.is_configured()
            ):
                async for chunk in self.fallback.stream_text(messages, max_tokens=bounded_max, temperature=temperature):
                    yield chunk
            else:
                raise

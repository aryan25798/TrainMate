"""OpenAI LLM provider adapter using official openai AsyncOpenAI client."""

from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator
from typing import Any

from openai import APIConnectionError, APIError, APITimeoutError, AsyncOpenAI, RateLimitError

from app.llm.base import (
    LLMMessage,
    LLMProvider,
    LLMProviderError,
    LLMResponse,
    LLMToolCall,
    LLMToolDefinition,
    LLMUsage,
)


class OpenAIProvider(LLMProvider):
    """Default OpenAI provider adapter."""

    name = "openai"

    def __init__(self, api_key: str, model: str, timeout_seconds: float = 30.0) -> None:
        self._api_key = api_key.strip()
        self.model = model
        self._timeout = timeout_seconds
        self._client = AsyncOpenAI(api_key=self._api_key, timeout=timeout_seconds) if self._api_key else None

    def is_configured(self) -> bool:
        return bool(self._api_key and self._client is not None)

    def _convert_messages(self, messages: list[LLMMessage]) -> list[dict[str, Any]]:
        converted: list[dict[str, Any]] = []
        for msg in messages:
            if msg.role == "tool":
                converted.append(
                    {
                        "role": "tool",
                        "tool_call_id": msg.tool_call_id or "call_0",
                        "content": msg.content,
                    }
                )
            elif msg.role == "assistant" and msg.tool_calls:
                converted.append(
                    {
                        "role": "assistant",
                        "content": msg.content or None,
                        "tool_calls": [
                            {
                                "id": tc.id,
                                "type": "function",
                                "function": {
                                    "name": tc.name,
                                    "arguments": json.dumps(tc.arguments),
                                },
                            }
                            for tc in msg.tool_calls
                        ],
                    }
                )
            else:
                converted.append({"role": msg.role, "content": msg.content})
        return converted

    async def generate(
        self,
        messages: list[LLMMessage],
        *,
        tools: list[LLMToolDefinition] | None = None,
        response_schema: dict[str, Any] | None = None,
        max_tokens: int = 2048,
        temperature: float = 0.0,
    ) -> LLMResponse:
        if not self._client:
            raise LLMProviderError(self.name, "OpenAI API key is not configured", retryable=False)

        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": self._convert_messages(messages),
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        if tools:
            kwargs["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": t.parameters_schema,
                    },
                }
                for t in tools
            ]
            kwargs["tool_choice"] = "auto"
        elif response_schema is not None:
            kwargs["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": "structured_output",
                    "strict": True,
                    "schema": response_schema,
                },
            }

        t0 = time.perf_counter()
        try:
            completion = await self._client.chat.completions.create(**kwargs)
        except (APITimeoutError, APIConnectionError, RateLimitError) as exc:
            raise LLMProviderError(self.name, f"Transient OpenAI error: {type(exc).__name__}", retryable=True) from exc
        except APIError as exc:
            raise LLMProviderError(self.name, f"OpenAI API error: {exc.message}", retryable=False) from exc

        latency_ms = (time.perf_counter() - t0) * 1000.0
        choice = completion.choices[0]
        msg = choice.message
        parsed_calls: list[LLMToolCall] = []
        if msg.tool_calls:
            for tc in msg.tool_calls:
                raw_args = tc.function.arguments or "{}"
                try:
                    args_dict = json.loads(raw_args)
                    if not isinstance(args_dict, dict):
                        args_dict = {}
                except json.JSONDecodeError:
                    args_dict = {}
                parsed_calls.append(LLMToolCall(id=tc.id, name=tc.function.name, arguments=args_dict))

        usage_obj = completion.usage
        usage = LLMUsage(
            prompt_tokens=int(usage_obj.prompt_tokens) if usage_obj else 0,
            completion_tokens=int(usage_obj.completion_tokens) if usage_obj else 0,
            total_tokens=int(usage_obj.total_tokens) if usage_obj else 0,
            latency_ms=latency_ms,
        )
        return LLMResponse(
            provider=self.name,
            model=self.model,
            content=msg.content or "",
            tool_calls=tuple(parsed_calls),
            usage=usage,
        )

    async def stream_text(
        self,
        messages: list[LLMMessage],
        *,
        max_tokens: int = 2048,
        temperature: float = 0.1,
    ) -> AsyncIterator[str]:
        if not self._client:
            raise LLMProviderError(self.name, "OpenAI API key is not configured", retryable=False)

        try:
            stream = await self._client.chat.completions.create(
                model=self.model,
                messages=self._convert_messages(messages),  # type: ignore[arg-type]
                max_tokens=max_tokens,
                temperature=temperature,
                stream=True,
            )
            async for chunk in stream:  # type: ignore[union-attr]
                if chunk.choices and chunk.choices[0].delta.content:
                    yield chunk.choices[0].delta.content
        except (APITimeoutError, APIConnectionError, RateLimitError) as exc:
            raise LLMProviderError(
                self.name, f"Transient OpenAI stream error: {type(exc).__name__}", retryable=True
            ) from exc
        except APIError as exc:
            raise LLMProviderError(self.name, f"OpenAI stream API error: {exc.message}", retryable=False) from exc

"""Google Gemini LLM provider adapter using official google-genai SDK."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any

from google import genai
from google.genai import types
from google.genai.errors import APIError

from app.llm.base import (
    LLMMessage,
    LLMProvider,
    LLMProviderError,
    LLMResponse,
    LLMToolCall,
    LLMToolDefinition,
    LLMUsage,
)


class GeminiProvider(LLMProvider):
    """Configurable Gemini alternative provider adapter."""

    name = "gemini"

    def __init__(self, api_key: str, model: str, timeout_seconds: float = 30.0) -> None:
        self._api_key = api_key.strip()
        self.model = model
        self._timeout = timeout_seconds
        self._client = genai.Client(api_key=self._api_key) if self._api_key else None

    def is_configured(self) -> bool:
        return bool(self._api_key and self._client is not None)

    def _split_system_and_contents(self, messages: list[LLMMessage]) -> tuple[str | None, list[types.Content]]:
        system_parts: list[str] = []
        contents: list[types.Content] = []
        pending_tool_parts: list[types.Part] = []

        def _flush_tool_parts() -> None:
            nonlocal pending_tool_parts
            if pending_tool_parts:
                contents.append(types.Content(role="user", parts=pending_tool_parts))
                pending_tool_parts = []

        for msg in messages:
            if msg.role == "system":
                system_parts.append(msg.content)
                continue

            if msg.role == "tool":
                try:
                    parsed = json.loads(msg.content)
                    resp_obj: dict[str, Any] = parsed if isinstance(parsed, dict) else {"result": parsed}
                except json.JSONDecodeError:
                    resp_obj = {"result": msg.content}
                pending_tool_parts.append(
                    types.Part.from_function_response(
                        name=msg.name or "tool",
                        response=resp_obj,
                    )
                )
                continue

            _flush_tool_parts()

            if msg.role == "user":
                contents.append(types.Content(role="user", parts=[types.Part.from_text(text=msg.content)]))
            elif msg.role == "assistant":
                parts: list[types.Part] = []
                if msg.content:
                    parts.append(types.Part.from_text(text=msg.content))
                for tc in msg.tool_calls:
                    parts.append(
                        types.Part(
                            function_call=types.FunctionCall(name=tc.name, args=tc.arguments),
                            thought_signature=tc.thought_signature,
                        )
                    )
                if parts:
                    contents.append(types.Content(role="model", parts=parts))

        _flush_tool_parts()
        sys_text = "\n\n".join(system_parts) if system_parts else None
        return sys_text, contents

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
            raise LLMProviderError(self.name, "Gemini API key is not configured", retryable=False)

        sys_text, contents = self._split_system_and_contents(messages)
        config_kwargs: dict[str, Any] = {
            "max_output_tokens": max_tokens,
            "temperature": temperature,
        }
        if sys_text:
            config_kwargs["system_instruction"] = sys_text
        if tools:
            decls = [
                types.FunctionDeclaration(
                    name=t.name,
                    description=t.description,
                    parameters_json_schema=t.parameters_schema,
                )
                for t in tools
            ]
            config_kwargs["tools"] = [types.Tool(function_declarations=decls)]
        elif response_schema is not None:
            config_kwargs["response_mime_type"] = "application/json"
            config_kwargs["response_json_schema"] = response_schema

        t0 = time.perf_counter()
        try:
            response = await self._client.aio.models.generate_content(
                model=self.model,
                contents=contents,
                config=types.GenerateContentConfig(**config_kwargs),
            )
        except APIError as exc:
            retryable = exc.code in {429, 500, 502, 503, 504}
            raise LLMProviderError(
                self.name, f"Gemini API error ({exc.code}): {exc.message}", retryable=retryable
            ) from exc
        except Exception as exc:
            raise LLMProviderError(self.name, f"Gemini request error: {type(exc).__name__}", retryable=True) from exc

        latency_ms = (time.perf_counter() - t0) * 1000.0
        tool_calls: list[LLMToolCall] = []
        text_chunks: list[str] = []

        candidates = response.candidates or []
        cand_parts = candidates[0].content.parts if candidates and candidates[0].content else None
        if cand_parts:
            for part in cand_parts:
                if getattr(part, "thought", False):
                    continue
                fc = getattr(part, "function_call", None)
                if fc is not None:
                    args = dict(fc.args) if fc.args else {}
                    sig = getattr(part, "thought_signature", None)
                    tool_calls.append(
                        LLMToolCall(
                            id=f"gem_{uuid.uuid4().hex[:12]}",
                            name=fc.name or "",
                            arguments=args,
                            thought_signature=sig if isinstance(sig, bytes) else None,
                        )
                    )
                elif getattr(part, "text", None):
                    text_chunks.append(str(part.text))
        elif response.function_calls:
            for fc in response.function_calls:
                args = dict(fc.args) if fc.args else {}
                tool_calls.append(
                    LLMToolCall(
                        id=f"gem_{uuid.uuid4().hex[:12]}",
                        name=fc.name or "",
                        arguments=args,
                    )
                )
        elif response.text:
            text_chunks.append(response.text)

        meta = response.usage_metadata
        prompt_tok = int(meta.prompt_token_count or 0) if meta else 0
        comp_tok = int(meta.candidates_token_count or 0) if meta else 0
        total_tok = int(meta.total_token_count or (prompt_tok + comp_tok)) if meta else (prompt_tok + comp_tok)

        return LLMResponse(
            provider=self.name,
            model=self.model,
            content="".join(text_chunks),
            tool_calls=tuple(tool_calls),
            usage=LLMUsage(
                prompt_tokens=prompt_tok,
                completion_tokens=comp_tok,
                total_tokens=total_tok,
                latency_ms=latency_ms,
            ),
        )

    async def stream_text(
        self,
        messages: list[LLMMessage],
        *,
        max_tokens: int = 2048,
        temperature: float = 0.1,
    ) -> AsyncIterator[str]:
        if not self._client:
            raise LLMProviderError(self.name, "Gemini API key is not configured", retryable=False)

        sys_text, contents = self._split_system_and_contents(messages)
        config = types.GenerateContentConfig(
            system_instruction=sys_text,
            max_output_tokens=max_tokens,
            temperature=temperature,
        )
        try:
            async for chunk in await self._client.aio.models.generate_content_stream(
                model=self.model,
                contents=contents,
                config=config,
            ):
                if chunk.text:
                    yield chunk.text
        except APIError as exc:
            retryable = exc.code in {429, 500, 502, 503, 504}
            raise LLMProviderError(self.name, f"Gemini stream error ({exc.code})", retryable=retryable) from exc

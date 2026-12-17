"""Provider-agnostic LLM data contracts and abstract base class."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any


class LLMProviderError(Exception):
    """Raised when an LLM provider fails or times out."""

    def __init__(self, provider: str, message: str, *, retryable: bool = True) -> None:
        super().__init__(f"[{provider}] {message}")
        self.provider = provider
        self.message = message
        self.retryable = retryable


@dataclass(frozen=True, slots=True)
class LLMToolDefinition:
    name: str
    description: str
    parameters_schema: dict[str, Any]


@dataclass(frozen=True, slots=True)
class LLMToolCall:
    id: str
    name: str
    arguments: dict[str, Any]
    thought_signature: bytes | None = None


@dataclass(frozen=True, slots=True)
class LLMMessage:
    role: str  # "system" | "user" | "assistant" | "tool"
    content: str
    name: str | None = None
    tool_call_id: str | None = None
    tool_calls: tuple[LLMToolCall, ...] = ()


@dataclass(frozen=True, slots=True)
class LLMUsage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    latency_ms: float = 0.0


@dataclass(frozen=True, slots=True)
class LLMResponse:
    provider: str
    model: str
    content: str
    tool_calls: tuple[LLMToolCall, ...] = ()
    usage: LLMUsage = field(default_factory=LLMUsage)


class LLMProvider(ABC):
    """Abstract interface implemented by OpenAI and Gemini adapters."""

    name: str
    model: str

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True when required credentials are present."""

    @abstractmethod
    async def generate(
        self,
        messages: list[LLMMessage],
        *,
        tools: list[LLMToolDefinition] | None = None,
        response_schema: dict[str, Any] | None = None,
        max_tokens: int = 2048,
        temperature: float = 0.0,
    ) -> LLMResponse:
        """Run a non-streaming completion (with optional tool-calling or JSON schema)."""

    @abstractmethod
    async def stream_text(
        self,
        messages: list[LLMMessage],
        *,
        max_tokens: int = 2048,
        temperature: float = 0.1,
    ) -> AsyncIterator[str]:
        """Yield streamed text chunks for final user-facing synthesis."""
        if False:
            yield ""

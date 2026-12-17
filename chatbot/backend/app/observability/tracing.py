"""OpenTelemetry setup for FastAPI, agents, LLM calls, MCP tools, and DB queries."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from opentelemetry import trace
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter

from app.config import Settings

_TRACER = trace.get_tracer("trainmate-chatbot")


def configure_tracing(app: Any, settings: Settings) -> None:
    """Configure OpenTelemetry tracer provider when OTEL_ENABLED=true."""
    if not settings.otel_enabled:
        return
    resource = Resource.create({"service.name": settings.app_name, "deployment.environment": settings.app_env})
    provider = TracerProvider(resource=resource)
    provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))
    trace.set_tracer_provider(provider)
    FastAPIInstrumentor.instrument_app(app)


@contextmanager
def traced_span(name: str, attributes: dict[str, str | int | float | bool] | None = None) -> Iterator[Any]:
    """Context manager creating an OpenTelemetry span safely."""
    with _TRACER.start_as_current_span(name) as span:
        if attributes:
            for key, val in attributes.items():
                span.set_attribute(key, val)
        yield span

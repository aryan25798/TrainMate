"""Detached in-memory run manager for ChatGPT-style resumable SSE streaming."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any


def format_sse_event(event_name: str, data: dict[str, Any]) -> str:
    return f"event: {event_name}\ndata: {json.dumps(data, default=str)}\n\n"


@dataclass
class ActiveChatRun:
    """Single background agent turn whose SSE events can be replayed/re-subscribed."""

    key: tuple[int, str]
    request_hash: str
    thread_id: str
    events: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    finished: bool = False
    subscribers: set[asyncio.Queue[tuple[str, dict[str, Any]] | None]] = field(default_factory=set)
    task: asyncio.Task[None] | None = None
    _evict_task: asyncio.Task[None] | None = None

    def emit(self, event_name: str, data: dict[str, Any]) -> None:
        self.events.append((event_name, data))
        for q in tuple(self.subscribers):
            q.put_nowait((event_name, data))

    def finish(self) -> None:
        if self.finished:
            return
        self.finished = True
        for q in tuple(self.subscribers):
            q.put_nowait(None)

    def recorded_events_payload(self) -> list[dict[str, Any]]:
        return [{"event": name, "data": data} for name, data in self.events]

    async def subscribe(self, *, heartbeat_seconds: float = 15.0) -> AsyncIterator[str]:
        """Replay buffered events and stream live events without cancelling the run on disconnect."""
        queue: asyncio.Queue[tuple[str, dict[str, Any]] | None] = asyncio.Queue()
        # Snapshot buffer and register subscriber synchronously (no await in between)
        # so zero events are missed or duplicated between replay and live queue.
        replay = list(self.events)
        already_finished = self.finished
        if not already_finished:
            self.subscribers.add(queue)
        try:
            for ev_name, ev_data in replay:
                yield format_sse_event(ev_name, ev_data)
            if already_finished:
                return
            while True:
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=heartbeat_seconds)
                except TimeoutError:
                    yield ": keep-alive\n\n"
                    continue
                if item is None:
                    return
                ev_name, ev_data = item
                yield format_sse_event(ev_name, ev_data)
        finally:
            self.subscribers.discard(queue)


class ChatRunManager:
    """Registry of in-flight and recently completed chat runs keyed by (user_id, idempotency_key)."""

    def __init__(self, *, retention_seconds: float = 60.0) -> None:
        self._runs: dict[tuple[int, str], ActiveChatRun] = {}
        self._retention_seconds = retention_seconds

    def get(self, user_id: int, idempotency_key: str) -> ActiveChatRun | None:
        return self._runs.get((user_id, idempotency_key))

    def start(
        self,
        *,
        user_id: int,
        idempotency_key: str,
        request_hash: str,
        thread_id: str,
        runner: Callable[[ActiveChatRun], Awaitable[None]],
    ) -> ActiveChatRun:
        key = (user_id, idempotency_key)
        run = ActiveChatRun(key=key, request_hash=request_hash, thread_id=thread_id)
        self._runs[key] = run

        async def _wrapper() -> None:
            try:
                await runner(run)
            finally:
                run.finish()
                run._evict_task = asyncio.create_task(self._evict_later(key, run))

        run.task = asyncio.create_task(_wrapper())
        return run

    async def _evict_later(self, key: tuple[int, str], run: ActiveChatRun) -> None:
        try:
            await asyncio.sleep(self._retention_seconds)
            if self._runs.get(key) is run:
                del self._runs[key]
        except asyncio.CancelledError:
            pass

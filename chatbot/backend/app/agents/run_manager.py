"""Detached in-memory run manager for ChatGPT-style resumable sequenced SSE streaming."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any


def format_sse_event(event_name: str, data: dict[str, Any], *, seq: int | None = None) -> str:
    payload = {**data, "seq": seq} if seq is not None and "seq" not in data else data
    id_line = f"id: {seq}\n" if seq is not None else ""
    return f"{id_line}event: {event_name}\ndata: {json.dumps(payload, default=str)}\n\n"


@dataclass
class ActiveChatRun:
    """Single background agent turn whose sequenced SSE events can be replayed/re-subscribed."""

    key: tuple[int, str]
    request_hash: str
    thread_id: str
    events: list[tuple[int, str, dict[str, Any]]] = field(default_factory=list)
    _next_seq: int = 1
    finished: bool = False
    subscribers: set[asyncio.Queue[tuple[int, str, dict[str, Any]] | None]] = field(default_factory=set)
    task: asyncio.Task[None] | None = None
    _evict_task: asyncio.Task[None] | None = None

    def emit(self, event_name: str, data: dict[str, Any]) -> int:
        seq = self._next_seq
        self._next_seq += 1
        enriched = {**data, "seq": seq} if "seq" not in data else dict(data)
        self.events.append((seq, event_name, enriched))
        for q in tuple(self.subscribers):
            q.put_nowait((seq, event_name, enriched))
        return seq

    def finish(self) -> None:
        if self.finished:
            return
        self.finished = True
        for q in tuple(self.subscribers):
            q.put_nowait(None)

    def recorded_events_payload(self) -> list[dict[str, Any]]:
        return [{"seq": seq, "event": name, "data": data} for seq, name, data in self.events]

    async def subscribe(
        self,
        *,
        after_seq: int = 0,
        heartbeat_seconds: float = 15.0,
    ) -> AsyncIterator[str]:
        """Replay events with seq > after_seq and stream live events without cancelling on disconnect."""
        queue: asyncio.Queue[tuple[int, str, dict[str, Any]] | None] = asyncio.Queue()
        replay = [ev for ev in self.events if ev[0] > after_seq]
        already_finished = self.finished
        if not already_finished:
            self.subscribers.add(queue)
        try:
            for seq, ev_name, ev_data in replay:
                yield format_sse_event(ev_name, ev_data, seq=seq)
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
                seq, ev_name, ev_data = item
                if seq > after_seq:
                    yield format_sse_event(ev_name, ev_data, seq=seq)
        finally:
            self.subscribers.discard(queue)


class ChatRunManager:
    """Registry of in-flight and recently completed chat runs keyed by (user_id, idempotency_key)."""

    def __init__(self, *, retention_seconds: float = 120.0) -> None:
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

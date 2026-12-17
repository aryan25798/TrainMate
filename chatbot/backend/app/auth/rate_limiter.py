"""Per-IP and per-account sliding-window rate limiter with lockout backoff."""

from __future__ import annotations

import asyncio
import time
from collections import defaultdict, deque


class RateLimiter:
    """In-process sliding window rate limiter with exponential lockout backoff."""

    def __init__(self, max_attempts: int = 10, window_seconds: int = 60, lockout_seconds: int = 60) -> None:
        self._max_attempts = max_attempts
        self._window_seconds = window_seconds
        self._lockout_seconds = lockout_seconds
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._locked_until: dict[str, float] = {}
        self._lockouts_count: dict[str, int] = defaultdict(int)
        self._lock = asyncio.Lock()

    async def check_allowed(self, key: str) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        now = time.monotonic()
        async with self._lock:
            locked_until = self._locked_until.get(key, 0.0)
            if now < locked_until:
                return False, max(1, int(locked_until - now))

            bucket = self._events[key]
            cutoff = now - self._window_seconds
            while bucket and bucket[0] < cutoff:
                bucket.popleft()

            if len(bucket) >= self._max_attempts:
                self._lockouts_count[key] += 1
                backoff = min(self._lockout_seconds * (2 ** min(self._lockouts_count[key] - 1, 4)), 900)
                self._locked_until[key] = now + backoff
                return False, backoff

            bucket.append(now)
            return True, 0

    async def record_failure(self, key: str) -> None:
        """Record a failed attempt against a key (e.g. account identifier)."""
        await self.check_allowed(key)

    async def reset(self, key: str) -> None:
        """Clear lockout state on successful authentication."""
        async with self._lock:
            self._events.pop(key, None)
            self._locked_until.pop(key, None)
            self._lockouts_count.pop(key, None)

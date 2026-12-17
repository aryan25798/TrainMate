"""Transactional RLS session context, transient retry with jitter, and lock ordering."""

from __future__ import annotations

import asyncio
import random
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

import psycopg
from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from app.auth.models import CallerContext
from app.observability.metrics import DB_RETRIES_TOTAL
from app.observability.tracing import traced_span

TRANSIENT_SQLSTATES = frozenset({"40001", "40P01", "55P03", "57P01", "08006", "08003"})


class OptimisticConflictError(Exception):
    """Raised when a row's version changed concurrently."""

    def __init__(self, entity: str, entity_id: int, fresh_record: dict[str, object] | None = None) -> None:
        super().__init__(f"{entity} #{entity_id} was changed by someone else. Please review fresh data.")
        self.entity = entity
        self.entity_id = entity_id
        self.fresh_record = fresh_record


@asynccontextmanager
async def rls_transaction(
    pool: AsyncConnectionPool[AsyncConnection[dict[str, Any]]],
    caller: CallerContext | None,
    *,
    set_chatbot_role: bool = True,
) -> AsyncIterator[AsyncConnection[dict[str, Any]]]:
    """Open a single transaction, bind SET LOCAL RLS session settings, and commit/rollback cleanly.

    Because PostgreSQL SET LOCAL lasts strictly until transaction end, settings never leak
    across pooled connections.
    """
    async with pool.connection() as conn, conn.transaction():
        async with conn.cursor() as cur:
            if set_chatbot_role:
                await cur.execute("SET LOCAL ROLE chatbot_service")
            if caller is not None:
                await cur.execute(
                    "SELECT set_config('app.current_user_id', %s, true), "
                    "set_config('app.current_role', %s, true), "
                    "set_config('app.current_trainer_id', %s, true)",
                    (
                        str(caller.user_id),
                        caller.role.value,
                        str(caller.trainer_id) if caller.trainer_id is not None else "",
                    ),
                )
            else:
                await cur.execute(
                    "SELECT set_config('app.current_user_id', '', true), "
                    "set_config('app.current_role', '', true), "
                    "set_config('app.current_trainer_id', '', true)"
                )
        yield conn


async def run_with_transient_retry[T](
    operation: Callable[[], Awaitable[T]],
    *,
    max_attempts: int = 3,
    base_delay_seconds: float = 0.05,
) -> T:
    """Retry ONLY transient serialization/deadlock/connection errors with bounded exponential backoff."""
    attempt = 0
    while True:
        attempt += 1
        try:
            with traced_span("db.transaction", {"attempt": attempt}):
                return await operation()
        except psycopg.Error as exc:
            sqlstate = getattr(exc, "sqlstate", None) or ""
            is_transient = sqlstate in TRANSIENT_SQLSTATES or isinstance(exc, psycopg.OperationalError)
            if not is_transient or attempt >= max_attempts:
                raise
            DB_RETRIES_TOTAL.labels(sqlstate=sqlstate or "operational").inc()
            delay = min(base_delay_seconds * (2 ** (attempt - 1)), 1.0)
            jitter = random.uniform(0.0, delay * 0.4)  # noqa: S311
            await asyncio.sleep(delay + jitter)

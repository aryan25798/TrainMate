"""Async PostgreSQL connection pool management."""

from __future__ import annotations

from typing import Any

from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from app.config import Settings


class DatabaseManager:
    """Manages application pool and direct/session pool for checkpointer and SET LOCAL."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self.app_pool: AsyncConnectionPool[AsyncConnection[dict[str, Any]]] | None = None
        self.direct_pool: AsyncConnectionPool[AsyncConnection[dict[str, Any]]] | None = None

    async def open(self) -> None:
        """Open connection pools (never passes queries before ready)."""
        # Disable server-side prepared statements on app_pool so transaction-mode poolers work safely
        kwargs: dict[str, Any] = {"row_factory": dict_row, "autocommit": False, "prepare_threshold": 0}
        self.app_pool = AsyncConnectionPool(
            conninfo=self._settings.database_url,
            min_size=self._settings.db_pool_min_size,
            max_size=self._settings.db_pool_max_size,
            timeout=10.0,
            connection_class=AsyncConnection[dict[str, Any]],
            kwargs=kwargs,
            check=AsyncConnectionPool.check_connection,
            open=False,
        )
        await self.app_pool.open(wait=True)

        async def _configure_direct_conn(conn: AsyncConnection[dict[str, Any]]) -> None:
            await conn.execute("SET search_path TO chatbot, public")

        # Direct/session pool used by LangGraph PostgresSaver (autocommit=True per checkpointer contract)
        self.direct_pool = AsyncConnectionPool(
            conninfo=self._settings.database_direct_url,
            min_size=1,
            max_size=max(2, self._settings.db_pool_min_size),
            connection_class=AsyncConnection[dict[str, Any]],
            kwargs={"row_factory": dict_row, "autocommit": True, "prepare_threshold": 0},
            configure=_configure_direct_conn,
            check=AsyncConnectionPool.check_connection,
            open=False,
        )
        await self.direct_pool.open(wait=True)

    async def close(self) -> None:
        if self.app_pool is not None:
            await self.app_pool.close()
            self.app_pool = None
        if self.direct_pool is not None:
            await self.direct_pool.close()
            self.direct_pool = None

    async def health_check(self) -> bool:
        if self.app_pool is None:
            return False
        async with self.app_pool.connection() as conn, conn.cursor() as cur:
            await cur.execute("SELECT 1 AS ok")
            row = await cur.fetchone()
            return bool(row and row.get("ok") == 1)

"""FastAPI application entrypoint and lifespan manager."""

from __future__ import annotations

import asyncio
import os
import sys
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.agents.email_sync_service import EmailSyncService
from app.agents.graph import AgentOrchestrator
from app.agents.run_manager import ChatRunManager
from app.api.errors import register_exception_handlers
from app.api.middleware import (
    BodyLimitAndSpoofGuardMiddleware,
    RequestContextMiddleware,
    SecurityHeadersMiddleware,
)
from app.api.routers import admin, agent, auth, emails, health, metrics, notifications, resources
from app.config import Settings, get_settings
from app.db import hitl_repo
from app.db.pool import DatabaseManager
from app.db.reconciliation import check_trainer_workload_reconciliation
from app.db.transactions import rls_transaction
from app.llm.router import LLMRouter
from app.mcp_server.client import MCPToolClient
from app.mcp_server.executor import ToolExecutor
from app.observability.logging import configure_logging, get_logger
from app.observability.metrics import EVENT_LOOP_LAG_SECONDS
from app.observability.tracing import configure_tracing

logger = get_logger(__name__)


async def _reconciliation_loop(app: FastAPI, settings: Settings) -> None:
    while True:
        await asyncio.sleep(300)
        db: DatabaseManager | None = getattr(app.state, "db", None)
        if db is None or db.app_pool is None:
            continue
        try:
            async with rls_transaction(db.app_pool, None, set_chatbot_role=False) as conn:
                await check_trainer_workload_reconciliation(conn)
                async with conn.cursor() as cur:
                    await cur.execute(
                        "SELECT chatbot.prune_old_checkpoints(%s)", (settings.checkpoint_keep_per_thread,)
                    )
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("Scheduled workload reconciliation / checkpoint prune failed")


async def _hitl_expiry_loop(app: FastAPI, settings: Settings) -> None:
    while True:
        await asyncio.sleep(30)
        db: DatabaseManager | None = getattr(app.state, "db", None)
        if db is None or db.app_pool is None:
            continue
        try:
            async with rls_transaction(
                db.app_pool, None, set_chatbot_role=settings.db_set_chatbot_role, access="write"
            ) as conn:
                expired = await hitl_repo.expire_stale_hitls(conn)
                if expired:
                    logger.info("Expired stale HITL cards", extra={"extra_data": {"count": expired}})
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.debug("Scheduled HITL expiry sweep failed", exc_info=True)


async def _event_loop_lag_monitor() -> None:
    loop = asyncio.get_running_loop()
    interval = 2.0
    while True:
        expected = loop.time() + interval
        await asyncio.sleep(interval)
        lag = max(0.0, loop.time() - expected)
        EVENT_LOOP_LAG_SECONDS.set(lag)


def create_app(settings_override: Settings | None = None) -> FastAPI:
    settings = settings_override or get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        t_boot = time.perf_counter()
        app.state.ready = False
        db = DatabaseManager(settings)
        await db.open()
        llm_router = LLMRouter.from_settings(settings)
        executor = ToolExecutor(db, settings)
        mcp_client = MCPToolClient(executor, settings)
        orchestrator = AgentOrchestrator(db, llm_router, mcp_client, settings)
        orchestrator.init_checkpointer()
        email_sync = EmailSyncService(db, llm_router, settings)

        app.state.db = db
        app.state.llm_router = llm_router
        app.state.executor = executor
        app.state.mcp_client = mcp_client
        app.state.orchestrator = orchestrator
        app.state.email_sync = email_sync
        app.state.run_manager = ChatRunManager()
        app.state.cold_start_ms = round((time.perf_counter() - t_boot) * 1000.0, 2)
        app.state.ready = True

        recon_task: asyncio.Task[None] | None = None
        lag_task: asyncio.Task[None] | None = None
        expiry_task: asyncio.Task[None] | None = None
        if settings.app_env != "test":
            recon_task = asyncio.create_task(_reconciliation_loop(app, settings))
            lag_task = asyncio.create_task(_event_loop_lag_monitor())
            expiry_task = asyncio.create_task(_hitl_expiry_loop(app, settings))

        logger.info(
            "TrainMate Chatbot backend started",
            extra={"extra_data": {"env": settings.app_env, "cold_start_ms": app.state.cold_start_ms}},
        )
        try:
            yield
        finally:
            app.state.ready = False
            if recon_task is not None:
                recon_task.cancel()
            if lag_task is not None:
                lag_task.cancel()
            if expiry_task is not None:
                expiry_task.cancel()
            await db.close()
            logger.info("TrainMate Chatbot backend stopped")

    app = FastAPI(
        title="TrainMate Operations Chatbot API",
        version="1.0.0",
        docs_url="/api/docs" if settings.app_env != "production" else None,
        openapi_url="/api/openapi.json" if settings.app_env != "production" else None,
        lifespan=lifespan,
    )

    register_exception_handlers(app)
    configure_tracing(app, settings)

    # Middleware order (outermost added last)
    app.add_middleware(BodyLimitAndSpoofGuardMiddleware, max_body_bytes=settings.max_request_body_bytes)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-CSRF-Token", "X-Request-Id"],
    )

    app.include_router(health.router)
    app.include_router(metrics.router)

    # Mount under /api and versioned /api/v1
    for prefix in ("/api", "/api/v1"):
        api_group = APIRouter(prefix=prefix)
        api_group.include_router(auth.router, prefix="/auth")
        api_group.include_router(agent.router)
        api_group.include_router(notifications.router)
        api_group.include_router(emails.router)
        api_group.include_router(resources.router)
        api_group.include_router(admin.router)
        app.include_router(api_group)

    static_dir = Path(os.environ.get("FRONTEND_DIST_DIR", "/app/static")).resolve()
    index_file = static_dir / "index.html"
    if static_dir.is_dir() and index_file.is_file():
        assets_dir = static_dir / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="spa-assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa(full_path: str) -> FileResponse:
            if full_path.startswith(("api/", "api", "health", "ready", "metrics")):
                raise HTTPException(status_code=404, detail="Not Found")
            if full_path:
                candidate = (static_dir / full_path).resolve()
                if candidate.is_relative_to(static_dir) and candidate.is_file():
                    return FileResponse(candidate)
            return FileResponse(index_file)

    return app


app = create_app()


def run_dev_server(host: str = "127.0.0.1", port: int = 8000) -> None:
    """Run uvicorn with SelectorEventLoop on Windows so psycopg3 async pools work cleanly."""
    import uvicorn

    config = uvicorn.Config("app.main:app", host=host, port=port, log_level="info")
    server = uvicorn.Server(config)
    if sys.platform == "win32":
        import selectors

        asyncio.run(server.serve(), loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector()))
    else:
        asyncio.run(server.serve())


if __name__ == "__main__":
    run_dev_server()

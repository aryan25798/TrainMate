"""Liveness and readiness probes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from app.api.dependencies import get_db_manager
from app.config import Settings, get_settings
from app.db.pool import DatabaseManager

router = APIRouter(tags=["health"])


@router.get("/health")
async def liveness() -> dict[str, str]:
    """Zero-IO liveness probe."""
    return {"status": "ok"}


@router.get("/ready")
async def readiness(
    request: Request,
    db: DatabaseManager = Depends(get_db_manager),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> JSONResponse:
    """Readiness probe checking PostgreSQL and configured LLM provider."""
    db_ok = False
    try:
        db_ok = await db.health_check()
    except Exception:
        db_ok = False

    llm_router = getattr(request.app.state, "llm_router", None)
    llm_ok = (
        llm_router.is_configured()
        if llm_router is not None
        else bool(
            (settings.llm_provider == "openai" and settings.openai_api_key)
            or (settings.llm_provider == "gemini" and settings.gemini_api_key)
        )
    )

    overall_ok = db_ok and llm_ok
    payload: dict[str, Any] = {
        "status": "ready" if overall_ok else "degraded",
        "checks": {
            "database": "ok" if db_ok else "unavailable",
            "llm_provider": settings.llm_provider if llm_ok else f"{settings.llm_provider}_unconfigured",
        },
    }
    return JSONResponse(status_code=200 if overall_ok else 503, content=payload)

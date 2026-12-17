"""Notification REST endpoints for shell badge and notification center."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field

from app.api.dependencies import get_current_caller, get_db_manager
from app.auth.models import CallerContext
from app.config import Settings, get_settings
from app.db import notification_repo
from app.db.pool import DatabaseManager
from app.db.transactions import rls_transaction

router = APIRouter(prefix="/notifications", tags=["notifications"])


class MarkReadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    notification_ids: list[int] | None = Field(default=None, max_length=100)


@router.get("/unread-count")
async def unread_count(
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
    db: DatabaseManager = Depends(get_db_manager),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> dict[str, int]:
    assert db.app_pool is not None
    async with rls_transaction(db.app_pool, caller, set_chatbot_role=settings.db_set_chatbot_role) as conn:
        cnt = await notification_repo.get_unread_count(conn, caller.user_id)
    return {"unread_count": cnt}


@router.get("")
async def list_notifications(
    unread_only: bool = Query(default=False),
    limit: int = Query(default=30, ge=1, le=50),
    offset: int = Query(default=0, ge=0, le=1000),
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
    db: DatabaseManager = Depends(get_db_manager),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    assert db.app_pool is not None
    async with rls_transaction(db.app_pool, caller, set_chatbot_role=settings.db_set_chatbot_role) as conn:
        rows = await notification_repo.list_notifications(
            conn, caller.user_id, unread_only=unread_only, limit=limit, offset=offset
        )
    return {"notifications": rows}


@router.post("/mark-read")
async def mark_read(
    payload: MarkReadRequest,
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
    db: DatabaseManager = Depends(get_db_manager),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> dict[str, int]:
    assert db.app_pool is not None
    async with rls_transaction(db.app_pool, caller, set_chatbot_role=settings.db_set_chatbot_role) as conn:
        updated = await notification_repo.mark_notifications_read(
            conn, caller.user_id, notification_ids=payload.notification_ids
        )
    return {"marked_read": updated}

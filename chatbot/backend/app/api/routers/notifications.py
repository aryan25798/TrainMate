"""Notification REST endpoints for shell badge and notification center."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field

from app.api.dependencies import get_current_caller, get_db_manager
from app.auth.models import CallerContext, Role
from app.config import Settings, get_settings
from app.db import conversation_repo, notification_repo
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
    scope: str = Query(default="own"),
    limit: int = Query(default=20, ge=1, le=50),
    cursor: str | None = Query(default=None, max_length=128),
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
    db: DatabaseManager = Depends(get_db_manager),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    assert db.app_pool is not None
    before_id = conversation_repo.decode_id_cursor(cursor) if cursor else None
    async with rls_transaction(
        db.app_pool, caller, set_chatbot_role=settings.db_set_chatbot_role, access="read"
    ) as conn:
        if caller.role == Role.ADMIN and scope == "all":
            items, next_id, has_more = await notification_repo.list_all_notifications_paginated(
                conn, unread_only=unread_only, limit=limit, before_id=before_id
            )
        elif before_id is None:
            rows = await notification_repo.list_notifications(
                conn, caller.user_id, unread_only=unread_only, limit=limit + 1, offset=0
            )
            has_more = len(rows) > limit
            items = rows[:limit]
            next_id = int(items[-1]["notification_id"]) if has_more and items else None
        else:
            items, next_id, has_more = await notification_repo.list_notifications_paginated(
                conn, caller.user_id, unread_only=unread_only, limit=limit, before_id=before_id
            )
    next_cursor = conversation_repo.encode_id_cursor(next_id) if next_id is not None else None
    return {"notifications": items, "next_cursor": next_cursor, "has_more": has_more}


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

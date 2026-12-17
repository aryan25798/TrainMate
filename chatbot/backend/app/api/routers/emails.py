"""Admin compose and Coach inbox email endpoints."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from app.api.dependencies import get_db_manager, require_roles
from app.api.errors import ApiError
from app.auth.models import CallerContext, Role
from app.config import Settings, get_settings
from app.db import audit_repo, conversation_repo, email_repo, user_repo
from app.db.pool import DatabaseManager
from app.db.transactions import rls_transaction

router = APIRouter(tags=["emails"])


class SendSimulatedEmailRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    recipient_coach_user_id: int = Field(gt=0)
    subject: str = Field(min_length=2, max_length=255)
    body: str = Field(min_length=5, max_length=8000)


@router.post("/admin/emails", status_code=201)
async def send_admin_email(
    payload: SendSimulatedEmailRequest,
    request: Request,
    caller: CallerContext = Depends(require_roles(Role.ADMIN)),  # noqa: B008
    db: DatabaseManager = Depends(get_db_manager),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    assert db.app_pool is not None
    req_id = getattr(request.state, "request_id", str(uuid.uuid4()))

    async with rls_transaction(db.app_pool, caller, set_chatbot_role=settings.db_set_chatbot_role) as conn:
        recipient = await user_repo.get_user_by_id(conn, payload.recipient_coach_user_id)
        if recipient is None:
            raise ApiError(404, "not_found", "Recipient user not found")
        roles = await user_repo.get_user_roles(conn, int(recipient["user_id"]), str(recipient["role"]))
        if Role.COACH not in roles:
            raise ApiError(422, "validation_error", "Recipient user must hold COACH role")

        email_row = await email_repo.insert_simulated_email(
            conn,
            sender_user_id=caller.user_id,
            sender_email=caller.email,
            recipient_coach_user_id=int(recipient["user_id"]),
            subject=payload.subject,
            body=payload.body,
        )
        await audit_repo.append_audit_log(
            conn,
            actor_user_id=caller.user_id,
            actor_role=caller.role.value,
            action_type="SIMULATED_EMAIL_SENT",
            tool_name="send_simulated_email",
            args={"recipient_coach_user_id": payload.recipient_coach_user_id, "subject": payload.subject},
            result_status="OK",
            result_summary={"email_id": int(email_row["email_id"])},
            request_id=req_id,
        )
    return {"email": email_row}


@router.get("/admin/coaches")
async def list_coaches_for_admin(
    caller: CallerContext = Depends(require_roles(Role.ADMIN)),  # noqa: B008
    db: DatabaseManager = Depends(get_db_manager),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    assert db.app_pool is not None
    async with rls_transaction(db.app_pool, caller, set_chatbot_role=settings.db_set_chatbot_role) as conn:
        coaches = await user_repo.list_coach_users(conn)
    return {"coaches": coaches}


@router.get("/coach/emails")
async def list_coach_emails(
    limit: int = Query(default=20, ge=1, le=50),
    cursor: str | None = Query(default=None, max_length=128),
    caller: CallerContext = Depends(require_roles(Role.COACH)),  # noqa: B008
    db: DatabaseManager = Depends(get_db_manager),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    assert db.app_pool is not None
    before_id = conversation_repo.decode_id_cursor(cursor) if cursor else None
    async with rls_transaction(db.app_pool, caller, set_chatbot_role=settings.db_set_chatbot_role) as conn:
        if before_id is None:
            rows = await email_repo.list_coach_inbox(conn, caller.user_id, limit=limit + 1, offset=0)
            has_more = len(rows) > limit
            items = rows[:limit]
            next_id = int(items[-1]["email_id"]) if has_more and items else None
        else:
            items, next_id, has_more = await email_repo.list_coach_inbox_paginated(
                conn, caller.user_id, limit=limit, before_id=before_id
            )
    next_cursor = conversation_repo.encode_id_cursor(next_id) if next_id is not None else None
    return {"emails": items, "next_cursor": next_cursor, "has_more": has_more}

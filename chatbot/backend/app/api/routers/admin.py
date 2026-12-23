"""Direct CRUD & Admin Console REST endpoints sharing MCP tools, RBAC, HITL, and audit (no LLM)."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from app.api.dependencies import get_current_caller
from app.api.errors import ApiError
from app.auth.models import CallerContext, Role
from app.mcp_server.client import MCPToolClient
from app.mcp_server.schemas import ToolErrorCode, ToolExecutionResult

router = APIRouter(tags=["admin-console"])


def _mcp(request: Request) -> MCPToolClient:
    client: MCPToolClient | None = getattr(request.app.state, "mcp_client", None)
    if client is None:
        raise ApiError(503, "mcp_unavailable", "MCP client not initialized")
    return client


def _handle_tool_result(res: ToolExecutionResult, response: Response) -> dict[str, Any]:
    if res.ok:
        return res.data or {"ok": True}
    if res.error and res.error.code == ToolErrorCode.CONFIRMATION_REQUIRED and res.data:
        response.status_code = 202
        return {"status": "CONFIRMATION_REQUIRED", **res.data}
    if res.error:
        status_map = {
            ToolErrorCode.VALIDATION_ERROR: 422,
            ToolErrorCode.FORBIDDEN: 403,
            ToolErrorCode.NOT_FOUND: 404,
            ToolErrorCode.CONFLICT: 409,
            ToolErrorCode.TRANSIENT: 503,
        }
        raise ApiError(status_map.get(res.error.code, 400), res.error.code.value, res.error.message, res.error.details)
    raise ApiError(400, "tool_error", "Operation failed")


# ---------------------------------------------------------------------------
# Cohort CRUD, Status, Allocation & Override
# ---------------------------------------------------------------------------
class CohortCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cohort_code: str = Field(min_length=2, max_length=30)
    service_line: str = Field(min_length=1, max_length=100)
    stream: str = Field(min_length=1, max_length=100)
    required_skill: str = Field(min_length=1, max_length=300)
    trainee_count: int = Field(ge=1, le=1000)
    start_date: date
    end_date: date
    location: str = Field(min_length=1, max_length=100)
    vertical: str = Field(default="General", min_length=1, max_length=100)
    coach_user_id: int | None = Field(default=None, gt=0)
    leave_unassigned: bool = False


class CohortPatchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(ge=0)
    service_line: str | None = Field(default=None, min_length=1, max_length=100)
    stream: str | None = Field(default=None, min_length=1, max_length=100)
    required_skill: str | None = Field(default=None, min_length=1, max_length=300)
    trainee_count: int | None = Field(default=None, ge=1, le=1000)
    start_date: date | None = None
    end_date: date | None = None
    location: str | None = Field(default=None, min_length=1, max_length=100)
    vertical: str | None = Field(default=None, min_length=1, max_length=100)


class CohortStatusBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str = Field(min_length=1, max_length=30)
    reason: str | None = Field(default=None, max_length=500)
    trainer_id: int | None = Field(default=None, gt=0)
    expected_version: int | None = Field(default=None, ge=0)


class OverrideTrainerBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    trainer_id: int | None = Field(default=None, gt=0)
    new_trainer_id: int | None = Field(default=None, gt=0)
    reason: str = Field(min_length=3, max_length=500)


@router.post("/cohorts")
async def create_cohort_rest(
    body: CohortCreateBody,
    request: Request,
    response: Response,
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
) -> dict[str, Any]:
    res = await _mcp(request).call_tool(
        caller=caller,
        tool_name="create_cohort",
        arguments={**body.model_dump(mode="json"), "source": "form"},
        thread_id="admin-console",
    )
    return _handle_tool_result(res, response)


@router.patch("/cohorts/{cohort_id}")
async def update_cohort_rest(
    cohort_id: int,
    body: CohortPatchBody,
    request: Request,
    response: Response,
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
) -> dict[str, Any]:
    args = {"cohort_id": cohort_id, **{k: v for k, v in body.model_dump(mode="json").items() if v is not None}}
    res = await _mcp(request).call_tool(
        caller=caller,
        tool_name="update_cohort",
        arguments=args,
        thread_id="admin-console",
    )
    return _handle_tool_result(res, response)


@router.delete("/cohorts/{cohort_id}")
async def delete_cohort_rest(
    cohort_id: int,
    request: Request,
    response: Response,
    expected_version: int | None = Query(default=None, ge=0),
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
) -> dict[str, Any]:
    args: dict[str, Any] = {"cohort_id": cohort_id}
    if expected_version is not None:
        args["expected_version"] = expected_version
    res = await _mcp(request).call_tool(
        caller=caller,
        tool_name="delete_cohort",
        arguments=args,
        thread_id="admin-console",
    )
    return _handle_tool_result(res, response)


@router.put("/cohorts/{cohort_id}/status")
async def update_cohort_status_rest(
    cohort_id: int,
    body: CohortStatusBody,
    request: Request,
    response: Response,
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
) -> dict[str, Any]:
    if caller.role == Role.ADMIN:
        args: dict[str, Any] = {
            "cohort_id": cohort_id,
            "status": body.status.strip().upper(),
            "reason": (body.reason or "Admin status override").strip(),
        }
        if body.trainer_id is not None:
            args["trainer_id"] = body.trainer_id
        if body.expected_version is not None:
            args["expected_version"] = body.expected_version
        res = await _mcp(request).call_tool(
            caller=caller,
            tool_name="override_cohort_status",
            arguments=args,
            thread_id="admin-console",
        )
    else:
        args = {"cohort_id": cohort_id, "status": body.status.strip().upper()}
        if body.expected_version is not None:
            args["expected_version"] = body.expected_version
        res = await _mcp(request).call_tool(
            caller=caller,
            tool_name="change_cohort_status",
            arguments=args,
            thread_id="admin-console",
        )
    return _handle_tool_result(res, response)


@router.post("/cohorts/{cohort_id}/override-trainer")
async def override_trainer_rest(
    cohort_id: int,
    body: OverrideTrainerBody,
    request: Request,
    response: Response,
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
) -> dict[str, Any]:
    tid = body.new_trainer_id or body.trainer_id
    if tid is None:
        raise ApiError(422, "validation_error", "trainer_id is required")
    res = await _mcp(request).call_tool(
        caller=caller,
        tool_name="override_trainer",
        arguments={"cohort_id": cohort_id, "new_trainer_id": tid, "reason": body.reason},
        thread_id="admin-console",
    )
    return _handle_tool_result(res, response)


@router.post("/cohorts/{cohort_id}/allocate")
async def allocate_cohort_rest(
    cohort_id: int,
    request: Request,
    response: Response,
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
) -> dict[str, Any]:
    res = await _mcp(request).call_tool(
        caller=caller,
        tool_name="run_allocation",
        arguments={"cohort_id": cohort_id},
        thread_id="admin-console",
    )
    return _handle_tool_result(res, response)


@router.post("/cohorts/{cohort_id}/reallocate")
async def reallocate_cohort_rest(
    cohort_id: int,
    request: Request,
    response: Response,
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
) -> dict[str, Any]:
    res = await _mcp(request).call_tool(
        caller=caller,
        tool_name="reallocate_cohort",
        arguments={"cohort_id": cohort_id},
        thread_id="admin-console",
    )
    return _handle_tool_result(res, response)


# ---------------------------------------------------------------------------
# Trainer CRUD (ADMIN only)
# ---------------------------------------------------------------------------
class TrainerCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=100)
    email: str = Field(min_length=3, max_length=150)
    password: str = Field(min_length=6, max_length=255)
    skill_set: str = Field(min_length=1, max_length=500)
    experience_years: float = Field(default=0.0, ge=0.0, le=60.0)
    available_from: date
    available_till: date
    max_workload: int = Field(default=5, ge=1, le=50)


class TrainerPatchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=100)
    email: str | None = Field(default=None, min_length=3, max_length=150)
    skill_set: str | None = Field(default=None, min_length=1, max_length=500)
    experience_years: float | None = Field(default=None, ge=0.0, le=60.0)
    available_from: date | None = None
    available_till: date | None = None
    max_workload: int | None = Field(default=None, ge=1, le=50)


@router.post("/trainers")
async def create_trainer_rest(
    body: TrainerCreateBody,
    request: Request,
    response: Response,
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
) -> dict[str, Any]:
    res = await _mcp(request).call_tool(
        caller=caller,
        tool_name="create_trainer",
        arguments=body.model_dump(mode="json"),
        thread_id="admin-console",
    )
    return _handle_tool_result(res, response)


@router.patch("/trainers/{trainer_id}")
async def update_trainer_rest(
    trainer_id: int,
    body: TrainerPatchBody,
    request: Request,
    response: Response,
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
) -> dict[str, Any]:
    entry = {"trainer_id": trainer_id, **{k: v for k, v in body.model_dump(mode="json").items() if v is not None}}
    res = await _mcp(request).call_tool(
        caller=caller,
        tool_name="update_trainers",
        arguments={"updates": [entry]},
        thread_id="admin-console",
    )
    return _handle_tool_result(res, response)


class TrainerHardDeleteBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm_name: str = Field(min_length=1, max_length=150)


@router.delete("/trainers/{trainer_id}")
async def delete_trainer_rest(
    trainer_id: int,
    request: Request,
    response: Response,
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
) -> dict[str, Any]:
    res = await _mcp(request).call_tool(
        caller=caller,
        tool_name="delete_trainer",
        arguments={"trainer_id": trainer_id},
        thread_id="admin-console",
    )
    return _handle_tool_result(res, response)


@router.post("/trainers/{trainer_id}/restore")
async def restore_trainer_rest(
    trainer_id: int,
    request: Request,
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
) -> dict[str, Any]:
    """Admin-console-only restore of a soft-deleted trainer."""
    from app.db import audit_repo, trainer_repo
    from app.db.transactions import rls_transaction
    from app.guardrail.policy import AuthorizationError, assert_permission
    from app.mcp_server.tx_helpers import serialize_row

    try:
        assert_permission(caller, "trainer:restore")
    except AuthorizationError as exc:
        raise ApiError(403, "forbidden", exc.message) from exc

    db = request.app.state.db
    settings = request.app.state.executor._settings
    async with rls_transaction(
        db.app_pool, caller, set_chatbot_role=settings.db_set_chatbot_role, access="write"
    ) as conn:
        restored = await trainer_repo.restore_trainer_row(conn, trainer_id, updated_by=caller.user_id)
        if restored is None:
            raise ApiError(404, "not_found", f"Soft-deleted trainer #{trainer_id} not found.")
        await audit_repo.append_audit_log(
            conn,
            actor_user_id=caller.user_id,
            actor_role=caller.role.value,
            action_type="TRAINER_RESTORED",
            tool_name="restore_trainer",
            args={"trainer_id": trainer_id},
            result_status="OK",
            result_summary={"restored": True, "trainer_id": trainer_id},
            thread_id="admin-console",
        )
    return {"restored": True, "trainer": serialize_row(restored)}


@router.post("/trainers/{trainer_id}/hard-delete")
async def hard_delete_trainer_rest(
    trainer_id: int,
    body: TrainerHardDeleteBody,
    request: Request,
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
) -> dict[str, Any]:
    """Admin-console-only 2-step permanent delete: requires soft-delete first, zero cohort history, exact name match."""
    from psycopg import errors as pg_errors

    from app.db import audit_repo, trainer_repo
    from app.db.transactions import rls_transaction
    from app.guardrail.policy import AuthorizationError, assert_permission

    try:
        assert_permission(caller, "trainer:hard_delete")
    except AuthorizationError as exc:
        raise ApiError(403, "forbidden", exc.message) from exc

    db = request.app.state.db
    settings = request.app.state.executor._settings
    async with rls_transaction(
        db.app_pool, caller, set_chatbot_role=settings.db_set_chatbot_role, access="hard_delete"
    ) as conn:
        tr = await trainer_repo.get_trainer_by_id(conn, trainer_id, include_deleted=True, for_update=True)
        if tr is None:
            raise ApiError(404, "not_found", f"Trainer #{trainer_id} not found.")
        if tr.get("deleted_at") is None:
            raise ApiError(409, "soft_delete_required", "Trainer must be soft-deleted before permanent deletion.")
        if str(tr.get("name", "")).strip() != body.confirm_name.strip():
            raise ApiError(400, "name_mismatch", "Typed name does not exactly match the trainer's name.")
        hist_cnt = await trainer_repo.count_trainer_cohort_history(conn, trainer_id)
        if hist_cnt > 0:
            raise ApiError(
                409,
                "cohort_history_exists",
                f"Cannot permanently delete trainer #{trainer_id}: {hist_cnt} cohort record(s) reference this trainer.",
            )
        try:
            deleted = await trainer_repo.delete_trainer_row(conn, trainer_id)
        except pg_errors.ForeignKeyViolation as exc:
            raise ApiError(
                409,
                "foreign_key_restrict",
                "Database blocked permanent delete because cohort history still references this trainer.",
            ) from exc
        if not deleted:
            raise ApiError(409, "hard_delete_failed", "Trainer could not be permanently deleted.")
        await audit_repo.append_audit_log(
            conn,
            actor_user_id=caller.user_id,
            actor_role=caller.role.value,
            action_type="TRAINER_HARD_DELETED",
            tool_name="hard_delete_trainer",
            args={"trainer_id": trainer_id, "name": str(tr.get("name", ""))},
            result_status="OK",
            result_summary={"hard_deleted": True, "trainer_id": trainer_id},
            thread_id="admin-console",
        )
    return {"hard_deleted": True, "trainer_id": trainer_id}


# ---------------------------------------------------------------------------
# User CRUD & Password Reset (ADMIN only)
# ---------------------------------------------------------------------------
class UserCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=100)
    email: str = Field(min_length=3, max_length=150)
    password: str | None = Field(default=None, min_length=6, max_length=255)
    role: Literal["ADMIN", "COACH", "TRAINER"]


class UserPatchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=100)
    email: str | None = Field(default=None, min_length=3, max_length=150)
    role: Literal["ADMIN", "COACH", "TRAINER"] | None = None
    active: bool | None = None
    confirm_email_change: bool = False


class ResetPasswordBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    new_password: str | None = Field(default=None, min_length=6, max_length=255)


class SafeDeleteUserBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm_email: str = Field(min_length=3, max_length=150)
    delete_chat_history: bool = True
    cohort_reassignments: dict[str, int | None] = Field(default_factory=dict)


@router.get("/coaches")
async def list_coaches_rest(
    request: Request,
    response: Response,
    query: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=5000),
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
) -> dict[str, Any]:
    args: dict[str, Any] = {"limit": limit, "offset": offset}
    if query:
        args["query"] = query
    res = await _mcp(request).call_tool(
        caller=caller,
        tool_name="list_coaches",
        arguments=args,
        thread_id="admin-console",
    )
    return _handle_tool_result(res, response)


@router.get("/users")
async def list_users_rest(
    request: Request,
    response: Response,
    query: str | None = Query(default=None, max_length=120),
    role: Literal["ADMIN", "COACH", "TRAINER"] | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=50),
    offset: int = Query(default=0, ge=0, le=1000),
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
) -> dict[str, Any]:
    args: dict[str, Any] = {"limit": limit, "offset": offset}
    if query:
        args["query"] = query
    if role:
        args["role"] = role
    res = await _mcp(request).call_tool(
        caller=caller,
        tool_name="list_users",
        arguments=args,
        thread_id="admin-console",
    )
    return _handle_tool_result(res, response)


@router.post("/users")
async def create_user_rest(
    body: UserCreateBody,
    request: Request,
    response: Response,
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
) -> dict[str, Any]:
    res = await _mcp(request).call_tool(
        caller=caller,
        tool_name="create_user",
        arguments=body.model_dump(mode="json"),
        thread_id="admin-console",
    )
    return _handle_tool_result(res, response)


@router.get("/users/{user_id}")
async def get_user_rest(
    user_id: int,
    request: Request,
    response: Response,
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
) -> dict[str, Any]:
    res = await _mcp(request).call_tool(
        caller=caller,
        tool_name="list_users",
        arguments={"limit": 50, "offset": 0},
        thread_id="admin-console",
    )
    data = _handle_tool_result(res, response)
    for u in data.get("users", []):
        if int(u.get("user_id", -1)) == user_id:
            return {"user": u}
    raise ApiError(404, "not_found", f"User #{user_id} not found")


@router.patch("/users/{user_id}")
async def update_user_rest(
    user_id: int,
    body: UserPatchBody,
    request: Request,
    response: Response,
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
) -> dict[str, Any]:
    args = {"user_id": user_id, **{k: v for k, v in body.model_dump(mode="json").items() if v is not None}}
    res = await _mcp(request).call_tool(
        caller=caller,
        tool_name="update_user",
        arguments=args,
        thread_id="admin-console",
    )
    return _handle_tool_result(res, response)


@router.get("/users/{user_id}/delete-preview")
async def delete_user_preview_rest(
    user_id: int,
    request: Request,
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
) -> dict[str, Any]:
    if caller.role != Role.ADMIN:
        raise ApiError(403, "forbidden", "Only ADMIN can inspect user delete preview")
    from app.config import get_settings
    from app.db import user_repo
    from app.db.transactions import rls_transaction

    db = request.app.state.db
    settings = get_settings()
    async with rls_transaction(
        db.app_pool, caller, set_chatbot_role=settings.db_set_chatbot_role, access="read"
    ) as conn:
        preview = await user_repo.get_user_delete_preview(conn, user_id)
    if preview is None:
        raise ApiError(404, "not_found", f"User #{user_id} not found")
    return preview


@router.delete("/users/{user_id}")
async def delete_user_rest(
    user_id: int,
    request: Request,
    response: Response,
    body: SafeDeleteUserBody | None = None,
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
) -> dict[str, Any]:
    if body is not None:
        if caller.role != Role.ADMIN:
            raise ApiError(403, "forbidden", "Only ADMIN can delete users")
        if user_id == caller.user_id:
            raise ApiError(422, "validation_error", "You cannot delete your own account.")
        from app.config import get_settings
        from app.db import audit_repo, user_repo
        from app.db.transactions import rls_transaction

        db = request.app.state.db
        settings = get_settings()
        reassignments = {int(k): v for k, v in body.cohort_reassignments.items()}
        async with rls_transaction(
            db.app_pool, caller, set_chatbot_role=settings.db_set_chatbot_role, access="write"
        ) as conn:
            target = await user_repo.get_user_by_id(conn, user_id)
            if target is None:
                raise ApiError(404, "not_found", f"User #{user_id} not found")
            if body.confirm_email.strip().lower() != str(target["email"]).strip().lower():
                raise ApiError(422, "validation_error", "Typed email does not match this user's email address.")
            if str(target["role"]).upper() == "ADMIN" and await user_repo.count_admin_users(conn) <= 1:
                raise ApiError(422, "validation_error", "Cannot delete the last remaining Admin account.")
            try:
                summary = await user_repo.execute_safe_user_delete(
                    conn,
                    target_user_id=user_id,
                    actor_user_id=caller.user_id,
                    delete_chat_history=body.delete_chat_history,
                    cohort_reassignments=reassignments,
                )
            except ValueError as exc:
                raise ApiError(409, "conflict", str(exc)) from exc
            await audit_repo.append_audit_log(
                conn,
                actor_user_id=caller.user_id,
                actor_role=caller.role.value,
                actor_email=caller.email,
                action_type="USER_DELETED",
                tool_name="delete_user",
                args={"user_id": user_id, "deleted_user_email": str(target["email"])},
                result_status="OK",
                result_summary=summary,
                thread_id="admin-console",
            )
        return {"deleted": True, "user_id": user_id, "email": str(target["email"]), "summary": summary}

    res = await _mcp(request).call_tool(
        caller=caller,
        tool_name="delete_user",
        arguments={"user_id": user_id},
        thread_id="admin-console",
    )
    return _handle_tool_result(res, response)


@router.post("/users/{user_id}/password-reset")
@router.post("/users/{user_id}/reset-password")
async def reset_user_password_rest(
    user_id: int,
    request: Request,
    response: Response,
    body: ResetPasswordBody | None = None,
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
) -> dict[str, Any]:
    args: dict[str, Any] = {"user_id": user_id}
    if body is not None and body.new_password:
        args["new_password"] = body.new_password
    res = await _mcp(request).call_tool(
        caller=caller,
        tool_name="reset_user_password",
        arguments=args,
        thread_id="admin-console",
    )
    return _handle_tool_result(res, response)


# ---------------------------------------------------------------------------
# Notifications Create/Delete & Audit Read (ADMIN only)
# ---------------------------------------------------------------------------
class NotificationCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    receiver_user_id: int = Field(gt=0)
    cohort_id: int | None = Field(default=None, gt=0)
    notification_type: str = Field(min_length=2, max_length=50)
    message: str = Field(min_length=1, max_length=500)


@router.post("/notifications")
async def create_notification_rest(
    body: NotificationCreateBody,
    request: Request,
    response: Response,
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
) -> dict[str, Any]:
    res = await _mcp(request).call_tool(
        caller=caller,
        tool_name="create_notification",
        arguments=body.model_dump(mode="json"),
        thread_id="admin-console",
    )
    return _handle_tool_result(res, response)


@router.delete("/notifications/{notification_id}")
async def delete_notification_rest(
    notification_id: int,
    request: Request,
    response: Response,
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
) -> dict[str, Any]:
    res = await _mcp(request).call_tool(
        caller=caller,
        tool_name="delete_notification",
        arguments={"notification_id": notification_id},
        thread_id="admin-console",
    )
    return _handle_tool_result(res, response)


@router.get("/audit")
async def list_audit_rest(
    request: Request,
    response: Response,
    actor_user_id: int | None = Query(default=None, gt=0),
    tool_name: str | None = Query(default=None, max_length=100),
    date_from: str | None = Query(default=None, max_length=40),
    date_to: str | None = Query(default=None, max_length=40),
    limit: int = Query(default=30, ge=1, le=50),
    before_id: int | None = Query(default=None, gt=0),
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
) -> dict[str, Any]:
    args: dict[str, Any] = {"limit": limit}
    if actor_user_id is not None:
        args["actor_user_id"] = actor_user_id
    if tool_name:
        args["tool_name"] = tool_name
    if date_from:
        args["date_from"] = date_from
    if date_to:
        args["date_to"] = date_to
    if before_id is not None:
        args["before_id"] = before_id
    res = await _mcp(request).call_tool(
        caller=caller,
        tool_name="list_audit_logs",
        arguments=args,
        thread_id="admin-console",
    )
    return _handle_tool_result(res, response)

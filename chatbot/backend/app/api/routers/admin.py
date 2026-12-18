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
        arguments=body.model_dump(mode="json"),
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


# ---------------------------------------------------------------------------
# User CRUD & Password Reset (ADMIN only)
# ---------------------------------------------------------------------------
class UserCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=100)
    email: str = Field(min_length=3, max_length=150)
    password: str = Field(min_length=6, max_length=255)
    role: Literal["ADMIN", "COACH", "TRAINER"]


class UserPatchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=100)
    email: str | None = Field(default=None, min_length=3, max_length=150)
    role: Literal["ADMIN", "COACH", "TRAINER"] | None = None


class ResetPasswordBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    new_password: str = Field(min_length=6, max_length=255)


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


@router.delete("/users/{user_id}")
async def delete_user_rest(
    user_id: int,
    request: Request,
    response: Response,
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
) -> dict[str, Any]:
    res = await _mcp(request).call_tool(
        caller=caller,
        tool_name="delete_user",
        arguments={"user_id": user_id},
        thread_id="admin-console",
    )
    return _handle_tool_result(res, response)


@router.post("/users/{user_id}/reset-password")
async def reset_user_password_rest(
    user_id: int,
    body: ResetPasswordBody,
    request: Request,
    response: Response,
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
) -> dict[str, Any]:
    res = await _mcp(request).call_tool(
        caller=caller,
        tool_name="reset_user_password",
        arguments={"user_id": user_id, "new_password": body.new_password},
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

"""Read-only resource endpoints for Cohort and Trainer detail pages (3-layer RBAC)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request

from app.api.dependencies import get_current_caller
from app.api.errors import ApiError
from app.auth.models import CallerContext
from app.mcp_server.client import MCPToolClient
from app.mcp_server.schemas import ToolErrorCode

router = APIRouter(tags=["resources"])


def _mcp(request: Request) -> MCPToolClient:
    client: MCPToolClient | None = getattr(request.app.state, "mcp_client", None)
    if client is None:
        raise ApiError(503, "mcp_unavailable", "MCP client not initialized")
    return client


def _raise_tool_error(code: ToolErrorCode, message: str) -> None:
    status_map = {
        ToolErrorCode.VALIDATION_ERROR: 422,
        ToolErrorCode.FORBIDDEN: 403,
        ToolErrorCode.NOT_FOUND: 404,
        ToolErrorCode.CONFLICT: 409,
        ToolErrorCode.CONFIRMATION_REQUIRED: 409,
        ToolErrorCode.TRANSIENT: 503,
    }
    raise ApiError(status_map.get(code, 400), code.value, message)


@router.get("/cohorts")
async def list_cohorts(
    request: Request,
    query: str | None = Query(default=None, max_length=120),
    status: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0, le=1000),
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
) -> dict[str, Any]:
    args: dict[str, Any] = {"limit": limit, "offset": offset}
    if query:
        args["query"] = query
    if status:
        args["status"] = status
    res = await _mcp(request).call_tool(caller=caller, tool_name="search_cohorts", arguments=args)
    if not res.ok and res.error:
        _raise_tool_error(res.error.code, res.error.message)
    return res.data or {"count": 0, "cohorts": []}


@router.get("/cohorts/{cohort_id}")
async def get_cohort_detail(
    cohort_id: int,
    request: Request,
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
) -> dict[str, Any]:
    res = await _mcp(request).call_tool(
        caller=caller, tool_name="explain_allocation", arguments={"cohort_id": cohort_id}
    )
    if not res.ok and res.error:
        _raise_tool_error(res.error.code, res.error.message)
    return res.data or {}


@router.get("/trainers")
async def list_trainers(
    request: Request,
    query: str | None = Query(default=None, max_length=120),
    skill: str | None = Query(default=None, max_length=100),
    only_available: bool = Query(default=False),
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0, le=1000),
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
) -> dict[str, Any]:
    args: dict[str, Any] = {"only_available": only_available, "limit": limit, "offset": offset}
    if query:
        args["query"] = query
    if skill:
        args["skill"] = skill
    res = await _mcp(request).call_tool(caller=caller, tool_name="search_trainers", arguments=args)
    if not res.ok and res.error:
        _raise_tool_error(res.error.code, res.error.message)
    return res.data or {"count": 0, "trainers": []}


@router.get("/trainers/{trainer_id}")
async def get_trainer_detail(
    trainer_id: int,
    request: Request,
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
) -> dict[str, Any]:
    res = await _mcp(request).call_tool(
        caller=caller, tool_name="get_trainer_capacity", arguments={"trainer_id": trainer_id}
    )
    if not res.ok and res.error:
        _raise_tool_error(res.error.code, res.error.message)
    return res.data or {}

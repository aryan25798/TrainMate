"""Read-only resource endpoints for Cohort, Trainer, and aggregated Insights (3-layer RBAC)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request

from app.api.dependencies import get_current_caller, get_db_manager
from app.api.errors import ApiError
from app.auth.models import CallerContext, Role
from app.config import Settings, get_settings
from app.db.pool import DatabaseManager
from app.db.transactions import rls_transaction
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


@router.get("/insights/summary")
async def get_insights_summary(
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
    db: DatabaseManager = Depends(get_db_manager),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    """Role-scoped server-side SQL aggregation for Quick Insights without transferring full lists."""
    assert db.app_pool is not None
    async with (
        rls_transaction(db.app_pool, caller, set_chatbot_role=settings.db_set_chatbot_role) as conn,
        conn.cursor() as cur,
    ):
        if caller.role == Role.ADMIN:
            await cur.execute(
                """
                SELECT
                  COUNT(*)::int AS total_cohorts,
                  COUNT(*) FILTER (
                    WHERE assigned_trainer_id IS NULL OR status = 'UNASSIGNED'
                  )::int AS pending_allocations
                FROM public.cohort
                """
            )
            c_row = await cur.fetchone() or {}
            await cur.execute(
                """
                SELECT
                  COUNT(*)::int AS total_trainers,
                  COUNT(*) FILTER (WHERE current_workload < max_workload)::int AS active_trainers
                FROM public.trainer
                """
            )
            t_row = await cur.fetchone() or {}
            return {
                "role": caller.role.value,
                "total_cohorts": int(c_row.get("total_cohorts", 0)),
                "pending_allocations": int(c_row.get("pending_allocations", 0)),
                "active_trainers": int(t_row.get("active_trainers", 0)),
                "total_trainers": int(t_row.get("total_trainers", 0)),
            }

        if caller.role == Role.COACH:
            await cur.execute(
                """
                SELECT
                  COUNT(*)::int AS total_cohorts,
                  COUNT(*) FILTER (
                    WHERE assigned_trainer_id IS NULL OR status = 'UNASSIGNED'
                  )::int AS pending_allocations
                FROM public.cohort
                WHERE coach_user_id = %s
                """,
                (caller.user_id,),
            )
            c_row = await cur.fetchone() or {}
            await cur.execute(
                """
                SELECT
                  COUNT(*)::int AS total_emails,
                  COUNT(*) FILTER (WHERE s.email_id IS NULL)::int AS pending_emails
                FROM chatbot.simulated_email e
                LEFT JOIN chatbot.email_cohort_sync_log s ON s.email_id = e.email_id
                WHERE e.recipient_coach_user_id = %s
                """,
                (caller.user_id,),
            )
            e_row = await cur.fetchone() or {}
            return {
                "role": caller.role.value,
                "total_cohorts": int(c_row.get("total_cohorts", 0)),
                "pending_allocations": int(c_row.get("pending_allocations", 0)),
                "pending_emails": int(e_row.get("pending_emails", 0)),
                "total_emails": int(e_row.get("total_emails", 0)),
            }

        await cur.execute(
            """
            SELECT COUNT(*)::int AS total_cohorts
            FROM public.cohort c
            JOIN public.trainer t ON t.trainer_id = c.assigned_trainer_id
            WHERE t.user_id = %s
            """,
            (caller.user_id,),
        )
        c_row = await cur.fetchone() or {}
        await cur.execute(
            """
            SELECT current_workload, max_workload, available_from, available_till
            FROM public.trainer
            WHERE user_id = %s
            LIMIT 1
            """,
            (caller.user_id,),
        )
        trainer_row = await cur.fetchone()
        return {
            "role": caller.role.value,
            "total_cohorts": int(c_row.get("total_cohorts", 0)),
            "trainer_profile": (
                {
                    "current_workload": int(trainer_row["current_workload"]),
                    "max_workload": int(trainer_row["max_workload"]),
                    "available_from": str(trainer_row["available_from"]),
                    "available_till": str(trainer_row["available_till"]),
                }
                if trainer_row
                else None
            ),
        }

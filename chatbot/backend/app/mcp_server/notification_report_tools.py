"""Notification and reporting MCP tools."""

from __future__ import annotations

from typing import Any

from psycopg import AsyncConnection

from app.auth.models import CallerContext
from app.db import notification_repo
from app.mcp_server.schemas import (
    GetAllocationSummaryInput,
    GetDashboardSummaryInput,
    GetUnreadCountInput,
    ListNotificationsInput,
    MarkNotificationsReadInput,
    ToolExecutionResult,
)
from app.mcp_server.tx_helpers import serialize_row


async def tool_get_unread_count(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: GetUnreadCountInput,
) -> ToolExecutionResult:
    cnt = await notification_repo.get_unread_count(conn, caller.user_id)
    return ToolExecutionResult(
        ok=True,
        tool_name="get_unread_count",
        data={"unread_count": cnt},
    )


async def tool_list_notifications(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: ListNotificationsInput,
) -> ToolExecutionResult:
    rows = await notification_repo.list_notifications(
        conn,
        caller.user_id,
        unread_only=args.unread_only,
        limit=args.limit,
        offset=args.offset,
    )
    items = [serialize_row(r) for r in rows]
    return ToolExecutionResult(
        ok=True,
        tool_name="list_notifications",
        data={"count": len(items), "notifications": items},
        cards=[{"type": "notifications", "notifications": items}] if items else [],
    )


async def tool_mark_notifications_read(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: MarkNotificationsReadInput,
) -> ToolExecutionResult:
    updated = await notification_repo.mark_notifications_read(
        conn,
        caller.user_id,
        notification_ids=args.notification_ids,
    )
    return ToolExecutionResult(
        ok=True,
        tool_name="mark_notifications_read",
        data={"marked_read": updated},
    )


async def tool_get_dashboard_summary(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: GetDashboardSummaryInput,
) -> ToolExecutionResult:
    summary = await notification_repo.get_dashboard_summary(conn, caller)
    return ToolExecutionResult(
        ok=True,
        tool_name="get_dashboard_summary",
        data=summary,
        cards=[{"type": "dashboard_summary", "summary": summary}],
    )


async def tool_get_allocation_summary(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: GetAllocationSummaryInput,
) -> ToolExecutionResult:
    summary = await notification_repo.get_allocation_summary(conn, caller)
    return ToolExecutionResult(
        ok=True,
        tool_name="get_allocation_summary",
        data=summary,
        cards=[{"type": "allocation_summary", "summary": summary}],
    )

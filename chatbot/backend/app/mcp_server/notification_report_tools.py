"""Notification and reporting MCP tools."""

from __future__ import annotations

from typing import Any

from psycopg import AsyncConnection

from app.auth.models import CallerContext, Role
from app.db import audit_repo, notification_repo
from app.mcp_server.schemas import (
    CreateNotificationInput,
    DeleteNotificationInput,
    GetAllocationSummaryInput,
    GetDashboardSummaryInput,
    GetUnreadCountInput,
    ListAuditLogsInput,
    ListNotificationsInput,
    MarkNotificationsReadInput,
    ToolErrorCode,
    ToolErrorModel,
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


async def tool_create_notification(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: CreateNotificationInput,
) -> ToolExecutionResult:
    if caller.role != Role.ADMIN:
        return ToolExecutionResult(
            ok=False,
            tool_name="create_notification",
            error=ToolErrorModel(code=ToolErrorCode.FORBIDDEN, message="Only ADMIN can create notifications"),
        )
    await notification_repo.create_notification(
        conn,
        cohort_id=args.cohort_id,
        receiver_user_id=args.receiver_user_id,
        notification_type=args.notification_type,
        message=args.message,
    )
    return ToolExecutionResult(
        ok=True,
        tool_name="create_notification",
        data={
            "created": True,
            "receiver_user_id": args.receiver_user_id,
            "cohort_id": args.cohort_id,
            "notification_type": args.notification_type,
        },
    )


async def tool_delete_notification(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: DeleteNotificationInput,
) -> ToolExecutionResult:
    if caller.role != Role.ADMIN:
        return ToolExecutionResult(
            ok=False,
            tool_name="delete_notification",
            error=ToolErrorModel(code=ToolErrorCode.FORBIDDEN, message="Only ADMIN can delete notifications"),
        )
    deleted = await notification_repo.delete_notification_by_id(conn, args.notification_id)
    if not deleted:
        return ToolExecutionResult(
            ok=False,
            tool_name="delete_notification",
            error=ToolErrorModel(
                code=ToolErrorCode.NOT_FOUND, message=f"Notification #{args.notification_id} not found"
            ),
        )
    return ToolExecutionResult(
        ok=True,
        tool_name="delete_notification",
        data={"deleted": True, "notification_id": args.notification_id},
    )


async def tool_list_audit_logs(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: ListAuditLogsInput,
) -> ToolExecutionResult:
    if caller.role != Role.ADMIN:
        return ToolExecutionResult(
            ok=False,
            tool_name="list_audit_logs",
            error=ToolErrorModel(code=ToolErrorCode.FORBIDDEN, message="Only ADMIN can view audit logs"),
        )
    items, next_id, has_more = await audit_repo.list_audit_logs(
        conn,
        actor_user_id=args.actor_user_id,
        tool_name=args.tool_name,
        date_from=args.date_from,
        date_to=args.date_to,
        limit=args.limit,
        before_id=args.before_id,
    )
    serialized = [serialize_row(r) for r in items]
    return ToolExecutionResult(
        ok=True,
        tool_name="list_audit_logs",
        data={"logs": serialized, "next_id": next_id, "has_more": has_more},
    )

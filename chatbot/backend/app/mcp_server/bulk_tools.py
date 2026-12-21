"""Bulk MCP tools: select_records, propose_bulk_change, get_bulk_job_status."""

from __future__ import annotations

from typing import Any

from psycopg import AsyncConnection

from app.auth.models import CallerContext
from app.bulk.engine import BulkValidationError, build_bulk_proposal, select_records_and_snapshot
from app.config import get_settings
from app.db import bulk_repo
from app.mcp_server.schemas import (
    GetBulkJobStatusInput,
    ProposeBulkChangeInput,
    SelectRecordsInput,
    ToolErrorCode,
    ToolErrorModel,
    ToolExecutionResult,
)


def _map_bulk_error(code: str) -> ToolErrorCode:
    mapping = {
        "FORBIDDEN": ToolErrorCode.FORBIDDEN,
        "NOT_FOUND": ToolErrorCode.NOT_FOUND,
        "CONFLICT": ToolErrorCode.CONFLICT,
        "STALE_SNAPSHOT": ToolErrorCode.CONFLICT,
        "SCOPE_CONFIRMATION_REQUIRED": ToolErrorCode.VALIDATION_ERROR,
        "BATCH_LIMIT_EXCEEDED": ToolErrorCode.VALIDATION_ERROR,
    }
    return mapping.get(code, ToolErrorCode.VALIDATION_ERROR)


async def tool_select_records(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: SelectRecordsInput,
) -> ToolExecutionResult:
    settings = get_settings()
    try:
        data = await select_records_and_snapshot(
            conn,
            caller,
            settings,
            thread_id=args.thread_id or "default",
            entity=args.entity,
            filters=args.filters,
            cursor=args.cursor,
            page_size=args.page_size,
            for_bulk=True,
        )
    except BulkValidationError as exc:
        return ToolExecutionResult(
            ok=False,
            tool_name="select_records",
            error=ToolErrorModel(code=_map_bulk_error(exc.code), message=exc.message, details=exc.details),
        )
    cards: list[dict[str, Any]] = []
    if args.entity == "trainer" and data.get("rows"):
        cards.append({"type": "trainer_list", "trainers": data["rows"]})
    elif args.entity == "cohort" and data.get("rows"):
        cards.append({"type": "cohort_list", "cohorts": data["rows"]})
    return ToolExecutionResult(ok=True, tool_name="select_records", data=data, cards=cards)


async def tool_propose_bulk_change(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: ProposeBulkChangeInput,
) -> ToolExecutionResult:
    """Only invoked during preview validation; execution runs via BulkJobEngine on /api/agent/confirm."""
    settings = get_settings()
    try:
        proposal = await build_bulk_proposal(conn, caller, settings, args.model_dump(mode="json"))
    except BulkValidationError as exc:
        return ToolExecutionResult(
            ok=False,
            tool_name="propose_bulk_change",
            error=ToolErrorModel(code=_map_bulk_error(exc.code), message=exc.message, details=exc.details),
        )
    return ToolExecutionResult(
        ok=True,
        tool_name="propose_bulk_change",
        data={"proposal": proposal},
    )


async def tool_get_bulk_job_status(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: GetBulkJobStatusInput,
) -> ToolExecutionResult:
    job = await bulk_repo.get_bulk_job(conn, args.job_id)
    if job is None:
        return ToolExecutionResult(
            ok=False,
            tool_name="get_bulk_job_status",
            error=ToolErrorModel(code=ToolErrorCode.NOT_FOUND, message=f"Bulk job {args.job_id} not found"),
        )
    if caller.role.value != "ADMIN" and int(job["user_id"]) != caller.user_id:
        return ToolExecutionResult(
            ok=False,
            tool_name="get_bulk_job_status",
            error=ToolErrorModel(code=ToolErrorCode.FORBIDDEN, message="Not authorized to view this bulk job"),
        )
    failed_items = await bulk_repo.list_job_items(conn, job_id=args.job_id, status="FAILED", limit=50)
    return ToolExecutionResult(
        ok=True,
        tool_name="get_bulk_job_status",
        data={
            "job_id": str(job["job_id"]),
            "entity": job["entity"],
            "operation": job["operation"],
            "status": job["status"],
            "total_rows": job["total_rows"],
            "processed_rows": job["processed_rows"],
            "succeeded_rows": job["succeeded_rows"],
            "failed_rows": job["failed_rows"],
            "skipped_rows": job["skipped_rows"],
            "last_committed_chunk": job["last_committed_chunk"],
            "stored_summary": job.get("stored_summary") or {},
            "failed_items": [
                {
                    "entity_id": it.get("entity_id"),
                    "row_index": it.get("row_index"),
                    "reason": it.get("error_reason"),
                }
                for it in failed_items
            ],
        },
    )

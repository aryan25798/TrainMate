"""Bulk MCP tools: select_records, propose/stage bulk writes, resolve_target, read_back, job status."""

from __future__ import annotations

from typing import Any

from psycopg import AsyncConnection

from app.auth.models import CallerContext
from app.bulk.engine import BulkValidationError, build_bulk_proposal, select_records_and_snapshot
from app.config import get_settings
from app.db import bulk_repo, cohort_repo, snapshot_repo, trainer_repo
from app.guardrail.target_guard import names_agree
from app.mcp_server.schemas import (
    GetBulkJobStatusInput,
    ProposeBulkChangeInput,
    ReadBackInput,
    ResolveTargetInput,
    SelectRecordsInput,
    StageBulkWriteInput,
    ToolErrorCode,
    ToolErrorModel,
    ToolExecutionResult,
)
from app.mcp_server.tx_helpers import serialize_row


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
            page_size=min(args.page_size, 25),
            for_bulk=True,
        )
    except BulkValidationError as exc:
        return ToolExecutionResult(
            ok=False,
            tool_name="select_records",
            error=ToolErrorModel(code=_map_bulk_error(exc.code), message=exc.message, details=exc.details),
        )
    cards: list[dict[str, Any]] = []
    if args.entity in {"trainer", "cohort"}:
        cards.append(
            {
                "type": "result_table",
                "entity": args.entity,
                "total_count": data.get("total_count", 0),
                "returned_count": data.get("returned_count", 0),
                "next_cursor": data.get("next_cursor"),
                "snapshot_id": data.get("snapshot_id"),
                "filter_summary": data.get("filter_summary"),
                "definition_used": data.get("definition_used"),
                "rows": data.get("rows") or [],
            }
        )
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


async def tool_stage_bulk_write(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: StageBulkWriteInput,
) -> ToolExecutionResult:
    """Unified two-step staging tool for bulk create/update of cohorts or trainers."""
    settings = get_settings()
    op_map = {
        ("create", "cohort"): "create_cohorts",
        ("create", "trainer"): "create_trainers",
        ("update", "cohort"): "update_cohorts",
        ("update", "trainer"): "update_trainers",
    }
    mapped_op = op_map[(args.operation, args.entity)]
    payload = {
        "entity": args.entity,
        "operation": mapped_op,
        "rows": args.rows,
        "snapshot_id": args.snapshot_id,
        "values": args.values,
        "batch_offset": args.batch_offset,
        "batch_limit": args.batch_limit,
        "reason": args.reason,
    }
    try:
        proposal = await build_bulk_proposal(conn, caller, settings, payload)
    except BulkValidationError as exc:
        return ToolExecutionResult(
            ok=False,
            tool_name="stage_bulk_write",
            error=ToolErrorModel(code=_map_bulk_error(exc.code), message=exc.message, details=exc.details),
        )
    return ToolExecutionResult(ok=True, tool_name="stage_bulk_write", data={"proposal": proposal})


async def tool_resolve_target(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: ResolveTargetInput,
) -> ToolExecutionResult:
    """Server-side name/email/code candidate lookup that stores a result_set for pronoun resolution."""
    q = args.query.strip()
    candidates: list[dict[str, Any]] = []
    exact_count = 0
    if args.entity == "trainer":
        rows = await trainer_repo.search_trainers_scoped(conn, caller, query=q, limit=25, offset=0)
        for r in rows:
            sr = serialize_row(r)
            name = str(sr.get("name") or "")
            email = str(sr.get("email") or "")
            _agrees, is_exact = names_agree(q, name)
            if not is_exact and q.lower() == email.lower():
                is_exact = True
            if is_exact:
                exact_count += 1
            candidates.append(
                {
                    "id": int(sr["trainer_id"]),
                    "trainer_id": int(sr["trainer_id"]),
                    "name": name,
                    "email": email,
                    "status": "ACTIVE" if not sr.get("deleted_at") else "DELETED",
                    "exact_match": is_exact,
                    "current_workload": sr.get("current_workload"),
                }
            )
    else:
        rows = await cohort_repo.search_cohorts(conn, caller, query=q, limit=25, offset=0)
        for r in rows:
            sr = serialize_row(r)
            code = str(sr.get("cohort_code") or "")
            is_exact = code.lower() == q.lower()
            if is_exact:
                exact_count += 1
            candidates.append(
                {
                    "id": int(sr["cohort_id"]),
                    "cohort_id": int(sr["cohort_id"]),
                    "cohort_code": code,
                    "status": str(sr.get("status") or ""),
                    "exact_match": is_exact,
                }
            )

    ids = [int(c["id"]) for c in candidates]
    settings = get_settings()
    snap = await snapshot_repo.create_snapshot(
        conn,
        thread_id=args.thread_id or "default",
        user_id=caller.user_id,
        actor_role=caller.role.value,
        entity=args.entity,
        filters={"query": q},
        filter_summary=f"Name match for '{q}'",
        definition_used=f"active_{args.entity}s matching '{q}', ordered by primary key ASC",
        total_count=len(candidates),
        content_hash=snapshot_repo.compute_content_hash([(i, 0, "") for i in ids]),
        record_ids=ids,
        sample_rows=candidates[:20],
        data_quality={},
        ttl_seconds=settings.snapshot_ttl_seconds,
    )
    return ToolExecutionResult(
        ok=True,
        tool_name="resolve_target",
        data={
            "entity": args.entity,
            "query": q,
            "result_set_id": str(snap["snapshot_id"]),
            "exact_match_count": exact_count,
            "total_candidates": len(candidates),
            "candidates": candidates,
        },
    )


async def tool_read_back(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: ReadBackInput,
) -> ToolExecutionResult:
    """Re-query committed stored records (or live bulk job progress) before replying with a result."""
    if args.job_id:
        job = await bulk_repo.get_bulk_job(conn, args.job_id)
        if job is None:
            return ToolExecutionResult(
                ok=False,
                tool_name="read_back",
                error=ToolErrorModel(code=ToolErrorCode.NOT_FOUND, message=f"Bulk job {args.job_id} not found"),
            )
        status = str(job.get("status") or "").upper()
        processed = int(job.get("processed_rows") or 0)
        total = int(job.get("total_rows") or 0)
        if status in {"RUNNING", "PENDING"}:
            return ToolExecutionResult(
                ok=True,
                tool_name="read_back",
                data={
                    "status": "RUNNING",
                    "job_id": args.job_id,
                    "processed_rows": processed,
                    "total_rows": total,
                    "message": f"running, {processed:,} of {total:,} done",
                },
            )
        return ToolExecutionResult(
            ok=True,
            tool_name="read_back",
            data={
                "status": status,
                "job_id": args.job_id,
                "processed_rows": processed,
                "total_rows": total,
                "succeeded_rows": int(job.get("succeeded_rows") or 0),
                "failed_rows": int(job.get("failed_rows") or 0),
                "skipped_rows": int(job.get("skipped_rows") or 0),
                "stored_summary": job.get("stored_summary") or {},
            },
        )

    records: list[dict[str, Any]] = []
    if args.entity == "trainer":
        rows = await trainer_repo.search_trainers_scoped(
            conn, caller, ids=args.ids or None, include_deleted=True, limit=25, offset=0
        )
        records = [serialize_row(r) for r in rows]
    else:
        rows = await cohort_repo.search_cohorts(
            conn, caller, ids=args.ids or None, include_deleted=True, limit=25, offset=0
        )
        records = [serialize_row(r) for r in rows]
    return ToolExecutionResult(
        ok=True,
        tool_name="read_back",
        data={"status": "VERIFIED", "entity": args.entity, "count": len(records), "records": records},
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

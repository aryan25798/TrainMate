"""Unified bulk engine: snapshot selection, reconciliation, validation, chunked execution & undo."""

from __future__ import annotations

import calendar
import math
from collections.abc import Awaitable, Callable
from datetime import date, timedelta
from typing import Any, Literal

from psycopg import AsyncConnection
from psycopg import errors as pg_errors

from app.allocation.scorer import evaluate_trainer
from app.auth.models import CallerContext, Role
from app.auth.passwords import hash_password
from app.config import Settings
from app.db import audit_repo, bulk_repo, cohort_repo, notification_repo, snapshot_repo, trainer_repo, user_repo
from app.db.pool import DatabaseManager
from app.db.transactions import rls_transaction, savepoint
from app.guardrail.policy import check_bulk_permission
from app.mcp_server.tx_helpers import row_to_cohort_input, row_to_trainer_input, serialize_row
from app.observability.logging import get_logger

logger = get_logger(__name__)

ProgressCallback = Callable[[dict[str, Any]], Awaitable[None]]

VALID_OPERATIONS = frozenset(
    {
        "create_trainers",
        "create_cohorts",
        "update_trainers",
        "update_cohorts",
        "change_cohort_status",
        "assign_trainer",
        "extend_dates",
        "soft_delete",
        "hard_delete",
        "restore",
        "email_sync",
    }
)

COACH_ALLOWED_COHORT_STATUSES = frozenset({"ACTIVE", "COMPLETED", "CANCELLED"})
ALL_COHORT_STATUSES = frozenset({"PENDING", "PROCESSING", "UNASSIGNED", "ASSIGNED", "ACTIVE", "COMPLETED", "CANCELLED"})


class BulkValidationError(Exception):
    """Raised when a bulk selection or proposal fails deterministic server validation."""

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


def _add_months(src: date, months: int) -> date:
    total = (src.month - 1) + months
    year = src.year + total // 12
    month = total % 12 + 1
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(src.day, last_day))


def compute_extended_date(base: date, *, days: int = 0, months: int = 0, years: int = 0) -> date:
    """Deterministic month-end-safe date arithmetic (shared with calculate_date)."""
    out = _add_months(base, months + years * 12)
    return out + timedelta(days=days)


def _describe_filters(entity: str, filters: dict[str, Any]) -> str:
    parts: list[str] = []
    for k, v in filters.items():
        if v is None or v == "" or v == []:
            continue
        if k == "has_active_cohort":
            parts.append("has open cohorts" if v else "no open cohorts (excluding COMPLETED/CANCELLED)")
        elif k == "workload_eq":
            parts.append(f"stored current_workload = {v}")
        elif k == "workload_lt":
            parts.append(f"stored current_workload < {v}")
        elif k == "workload_gt":
            parts.append(f"stored current_workload > {v}")
        elif k == "skill_contains":
            parts.append(f"skill contains '{v}'")
        elif k == "name_contains":
            parts.append(f"name contains '{v}'")
        elif k == "available_on":
            parts.append(f"available on {v}")
        elif k == "only_available" and v:
            parts.append("available & below max workload")
        elif k == "only_deleted" and v:
            parts.append("soft-deleted only")
        elif k == "include_deleted" and v:
            parts.append("including soft-deleted")
        elif k == "ids":
            parts.append(f"{len(v)} explicit ID(s)")
        else:
            parts.append(f"{k} = {v}")
    return f"All non-deleted {entity}s" if not parts else f"{entity.capitalize()}s where " + ", ".join(parts)


def _parse_date(val: Any) -> date | None:
    if val is None or val == "":
        return None
    if isinstance(val, date):
        return val
    try:
        return date.fromisoformat(str(val).strip()[:10])
    except ValueError:
        return None


def _normalize_trainer_filters(raw: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key in (
        "query",
        "skill",
        "skill_contains",
        "name_contains",
        "only_available",
        "workload_eq",
        "workload_lt",
        "workload_gt",
        "has_active_cohort",
        "include_deleted",
        "only_deleted",
    ):
        if key in raw and raw[key] is not None:
            out[key] = raw[key]
    if raw.get("ids"):
        out["ids"] = [int(x) for x in raw["ids"]]
    if raw.get("available_on"):
        parsed = _parse_date(raw["available_on"])
        if parsed is None:
            raise BulkValidationError("VALIDATION_ERROR", f"Invalid available_on date: {raw['available_on']}")
        out["available_on"] = parsed
    return out


def _normalize_cohort_filters(raw: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key in ("query", "status", "service_line", "skill_contains", "has_trainer", "include_deleted", "only_deleted"):
        if key in raw and raw[key] is not None:
            out[key] = raw[key]
    if raw.get("ids"):
        out["ids"] = [int(x) for x in raw["ids"]]
    return out


def _json_safe_filters(filters: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in filters.items():
        if isinstance(v, date):
            out[k] = v.isoformat()
        else:
            out[k] = v
    return out


def max_rows_for_role(caller: CallerContext, settings: Settings) -> int:
    if caller.role == Role.ADMIN:
        return settings.bulk_max_rows_admin
    if caller.role == Role.COACH:
        return settings.bulk_max_rows_coach
    return 0


def check_bulk_role_access(caller: CallerContext, entity: str, operation: str | None = None) -> None:
    decision = check_bulk_permission(caller, entity, operation)
    if not decision.allowed:
        raise BulkValidationError("FORBIDDEN", decision.reason)


async def select_records_and_snapshot(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    settings: Settings,
    *,
    thread_id: str,
    entity: str,
    filters: dict[str, Any] | None = None,
    cursor: str | None = None,
    page_size: int = 20,
    for_bulk: bool = True,
) -> dict[str, Any]:
    """Server-side typed selection with exact counts, dual definitions, data quality & snapshot hash."""
    if entity not in {"trainer", "cohort", "email"}:
        raise BulkValidationError("VALIDATION_ERROR", f"Unsupported entity '{entity}'. Use trainer, cohort, or email.")
    if for_bulk:
        check_bulk_role_access(caller, entity)

    raw_filters = dict(filters or {})
    after_id: int | None = None
    if cursor:
        try:
            after_id = int(cursor)
        except ValueError as exc:
            raise BulkValidationError("VALIDATION_ERROR", "Invalid pagination cursor") from exc

    definition_used = ""
    disagreement: dict[str, Any] | None = None
    data_quality: dict[str, Any] = {}
    meta_tuples: list[tuple[int, int, str]] = []
    sample_rows: list[dict[str, Any]] = []
    total_count = 0
    next_cursor: str | None = None

    if entity == "trainer":
        norm = _normalize_trainer_filters(raw_filters)
        total_count = await trainer_repo.count_trainers_filtered(conn, caller, **norm)
        page_rows = await trainer_repo.search_trainers_scoped(
            conn,
            caller,
            after_id=after_id,
            limit=min(max(page_size, 1), 25),
            offset=0,
            **norm,
        )
        sample_rows = [serialize_row(r) for r in page_rows]
        if page_rows and len(page_rows) >= min(max(page_size, 1), 25):
            last_id = int(page_rows[-1]["trainer_id"])
            if (after_id is None and total_count > len(page_rows)) or (
                after_id is not None and len(page_rows) == page_size
            ):
                next_cursor = str(last_id)

        meta_rows = await trainer_repo.select_trainer_meta_filtered(conn, caller, max_rows=50000, **norm)
        meta_tuples = [
            (
                int(r["trainer_id"]),
                int(r.get("version") or 0),
                r["deleted_at"].isoformat() if r.get("deleted_at") else "",
            )
            for r in meta_rows
        ]
        # Report both definitions when asking about "no batches" / "0 workload"
        if "has_active_cohort" in norm or "workload_eq" in norm:
            no_open = await trainer_repo.count_trainers_filtered(conn, caller, has_active_cohort=False)
            zero_wl = await trainer_repo.count_trainers_filtered(conn, caller, workload_eq=0)
            if "has_active_cohort" in norm:
                definition_used = (
                    "open_cohorts: trainer appears as assigned_trainer_id on at least one non-deleted "
                    "cohort whose status is not COMPLETED or CANCELLED"
                )
            else:
                definition_used = "stored_current_workload: trainer.current_workload column value"
            if no_open != zero_wl:
                disagreement = {
                    "definitions_disagree": True,
                    "count_with_no_open_cohorts": no_open,
                    "count_with_zero_stored_workload": zero_wl,
                    "message": (
                        f"Definitions disagree: {no_open} trainer(s) have no open cohorts, "
                        f"while {zero_wl} trainer(s) have stored current_workload = 0. "
                        "Ask the user which definition they mean before deleting."
                    ),
                }
        else:
            definition_used = "active_trainers: public.trainer rows where deleted_at IS NULL, ordered by trainer_id ASC"
        data_quality = await snapshot_repo.compute_trainer_data_quality(conn)
        filter_summary = _describe_filters("trainer", _json_safe_filters(norm))
        stored_filters = _json_safe_filters(norm)

    elif entity == "cohort":
        norm = _normalize_cohort_filters(raw_filters)
        total_count = await cohort_repo.count_cohorts_filtered(conn, caller, **norm)
        page_rows = await cohort_repo.search_cohorts(
            conn,
            caller,
            after_id=after_id,
            limit=min(max(page_size, 1), 25),
            offset=0,
            **norm,
        )
        sample_rows = [serialize_row(r) for r in page_rows]
        if page_rows and len(page_rows) >= min(max(page_size, 1), 25) and total_count > len(page_rows):
            next_cursor = str(int(page_rows[-1]["cohort_id"]))
        meta_rows = await cohort_repo.select_cohort_meta_filtered(conn, caller, max_rows=50000, **norm)
        meta_tuples = [
            (
                int(r["cohort_id"]),
                int(r.get("version") or 0),
                r["deleted_at"].isoformat() if r.get("deleted_at") else "",
            )
            for r in meta_rows
        ]
        soft_del_refs = sum(1 for r in page_rows if r.get("assigned_trainer_deleted"))
        definition_used = "active_cohorts: public.cohort rows where deleted_at IS NULL, ordered by cohort_id ASC"
        data_quality = {"cohorts_referencing_soft_deleted_trainers_on_page": soft_del_refs}
        filter_summary = _describe_filters("cohort", _json_safe_filters(norm))
        stored_filters = _json_safe_filters(norm)

    else:  # email (Coach only)
        if caller.role != Role.COACH:
            raise BulkValidationError("FORBIDDEN", "Email intake selection is restricted to Coaches only.")
        async with conn.cursor() as cur:
            await cur.execute(
                """
                SELECT e.email_id, e.subject, e.sender_email, e.received_at
                FROM chatbot.simulated_email e
                LEFT JOIN chatbot.email_cohort_sync_log l ON l.email_id = e.email_id
                WHERE e.recipient_coach_user_id = %s AND l.email_id IS NULL
                ORDER BY e.email_id ASC
                """,
                (caller.user_id,),
            )
            email_rows = [dict(r) for r in await cur.fetchall()]
        total_count = len(email_rows)
        meta_tuples = [(int(r["email_id"]), 0, "") for r in email_rows]
        sample_rows = [serialize_row(r) for r in email_rows[: min(max(page_size, 1), 100)]]
        definition_used = "unprocessed_emails: simulated_email rows with no email_cohort_sync_log entry"
        filter_summary = "Unprocessed Admin-to-Coach intake emails"
        stored_filters = _json_safe_filters(raw_filters)

    content_hash = snapshot_repo.compute_content_hash(meta_tuples)
    record_ids = [t[0] for t in meta_tuples]

    snapshot = await snapshot_repo.create_snapshot(
        conn,
        thread_id=thread_id,
        user_id=caller.user_id,
        actor_role=caller.role.value,
        entity=entity,
        filters=stored_filters,
        filter_summary=filter_summary,
        definition_used=definition_used,
        total_count=total_count,
        content_hash=content_hash,
        record_ids=record_ids,
        sample_rows=sample_rows[:20],
        data_quality=data_quality,
        ttl_seconds=settings.snapshot_ttl_seconds,
    )
    sid = str(snapshot["snapshot_id"])
    return {
        "snapshot_id": sid,
        "result_set_id": sid,
        "entity": entity,
        "total_count": total_count,
        "returned_count": len(sample_rows),
        "next_cursor": next_cursor,
        "content_hash": content_hash,
        "filter_summary": filter_summary,
        "definition_used": definition_used,
        "definition_disagreement": disagreement,
        "data_quality": data_quality,
        "rows": sample_rows,
        "view_all_url": f"/api/agent/snapshots/{sid}/rows",
    }


async def verify_snapshot_freshness(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    snapshot: dict[str, Any],
) -> tuple[bool, int, str]:
    """Recompute live count and hash for a snapshot; returns (is_fresh, live_count, live_hash)."""
    entity = str(snapshot["entity"])
    filters = dict(snapshot.get("filters") or {})
    if entity == "trainer":
        norm = _normalize_trainer_filters(filters)
        live_count = await trainer_repo.count_trainers_filtered(conn, caller, **norm)
        meta_rows = await trainer_repo.select_trainer_meta_filtered(conn, caller, max_rows=50000, **norm)
        meta = [
            (
                int(r["trainer_id"]),
                int(r.get("version") or 0),
                r["deleted_at"].isoformat() if r.get("deleted_at") else "",
            )
            for r in meta_rows
        ]
    elif entity == "cohort":
        norm = _normalize_cohort_filters(filters)
        live_count = await cohort_repo.count_cohorts_filtered(conn, caller, **norm)
        meta_rows = await cohort_repo.select_cohort_meta_filtered(conn, caller, max_rows=50000, **norm)
        meta = [
            (
                int(r["cohort_id"]),
                int(r.get("version") or 0),
                r["deleted_at"].isoformat() if r.get("deleted_at") else "",
            )
            for r in meta_rows
        ]
    else:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                SELECT e.email_id
                FROM chatbot.simulated_email e
                LEFT JOIN chatbot.email_cohort_sync_log l ON l.email_id = e.email_id
                WHERE e.recipient_coach_user_id = %s AND l.email_id IS NULL
                ORDER BY e.email_id ASC
                """,
                (caller.user_id,),
            )
            rows = await cur.fetchall()
        live_count = len(rows)
        meta = [(int(r["email_id"]), 0, "") for r in rows]

    live_hash = snapshot_repo.compute_content_hash(meta)
    is_fresh = live_count == int(snapshot["total_count"]) and live_hash == str(snapshot["content_hash"])
    return is_fresh, live_count, live_hash


async def build_bulk_proposal(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    settings: Settings,
    args: dict[str, Any],
) -> dict[str, Any]:
    """Validate a bulk proposal, check freshness/overlap/caps, and build the HITL preview card."""
    operation = str(args.get("operation", "")).strip()
    if operation not in VALID_OPERATIONS:
        raise BulkValidationError("VALIDATION_ERROR", f"Unsupported bulk operation '{operation}'.")

    entity = str(args.get("entity", "")).strip()
    if entity not in {"trainer", "cohort", "email"}:
        raise BulkValidationError("VALIDATION_ERROR", f"Unsupported entity '{entity}'.")

    check_bulk_role_access(caller, entity, operation)

    # Section 7.2 / Failure 17: hard_delete NEVER runs in the chat path
    if operation == "hard_delete":
        raise BulkValidationError(
            "FORBIDDEN",
            "Permanent hard delete is only available in the Admin Console after soft-deleting a record.",
        )

    max_rows = max_rows_for_role(caller, settings)
    values = dict(args.get("values") or {})
    rows_input = list(args.get("rows") or [])
    reason = str(args.get("reason") or "").strip()
    snapshot_id = str(args["snapshot_id"]) if args.get("snapshot_id") else None
    batch_offset = int(args.get("batch_offset") or 0)
    batch_limit = int(args["batch_limit"]) if args.get("batch_limit") is not None else None
    scope_confirmed = bool(args.get("scope_confirmed", False))

    # Reject direct workload edits everywhere
    if "current_workload" in values:
        raise BulkValidationError(
            "VALIDATION_ERROR",
            "current_workload cannot be set directly; it is recomputed from open cohorts.",
        )

    # Create operations supply explicit rows instead of snapshot
    if operation in {"create_trainers", "create_cohorts"}:
        if not rows_input:
            raise BulkValidationError("VALIDATION_ERROR", f"{operation} requires at least one row in 'rows'.")
        if len(rows_input) > max_rows:
            raise BulkValidationError(
                "BATCH_LIMIT_EXCEEDED",
                f"Creation batch has {len(rows_input)} rows, exceeding your role limit of {max_rows} per approval. "
                "Split into smaller batches.",
            )
        preview_rows: list[dict[str, str]] = []
        rejected: list[dict[str, Any]] = []
        valid_rows: list[dict[str, Any]] = []
        seen_keys: set[str] = set()
        for idx, r in enumerate(rows_input):
            row_num = idx + 1
            reason_err: str | None = None
            if operation == "create_trainers":
                missing = [
                    k for k in ("name", "email", "skill_set", "available_from", "available_till") if not r.get(k)
                ]
                if missing:
                    reason_err = f"Missing required fields: {', '.join(missing)}"
                else:
                    email_norm = str(r["email"]).strip().lower()
                    if "@" not in email_norm:
                        reason_err = f"Invalid email '{r['email']}'"
                    elif email_norm in seen_keys:
                        reason_err = f"Duplicate email '{r['email']}' in batch"
                    else:
                        d_from = _parse_date(r.get("available_from"))
                        d_till = _parse_date(r.get("available_till"))
                        if not d_from or not d_till or d_till < d_from:
                            reason_err = "Invalid available_from / available_till dates"
                        else:
                            seen_keys.add(email_norm)
            else:
                missing = [
                    k
                    for k in (
                        "cohort_code",
                        "service_line",
                        "stream",
                        "required_skill",
                        "trainee_count",
                        "start_date",
                        "end_date",
                        "location",
                    )
                    if not r.get(k)
                ]
                if missing:
                    reason_err = f"Missing required fields: {', '.join(missing)}"
                else:
                    code_norm = str(r["cohort_code"]).strip().upper()
                    if code_norm in seen_keys:
                        reason_err = f"Duplicate cohort_code '{r['cohort_code']}' in batch"
                    else:
                        s_dt = _parse_date(r.get("start_date"))
                        e_dt = _parse_date(r.get("end_date"))
                        t_cnt = int(r.get("trainee_count") or 0)
                        if not s_dt or not e_dt or e_dt < s_dt:
                            reason_err = "Invalid start_date / end_date (end_date must be >= start_date)"
                        elif t_cnt <= 0:
                            reason_err = "trainee_count must be > 0"
                        else:
                            seen_keys.add(code_norm)
            if reason_err:
                rejected.append({"row_number": row_num, "row_index": idx, "reason": reason_err})
            else:
                valid_rows.append(r)
                if len(preview_rows) < 20:
                    if operation == "create_trainers":
                        preview_rows.append(
                            {
                                "target": str(r.get("name", f"Row {row_num}")),
                                "field": "create_trainer",
                                "old_value": "—",
                                "new_value": f"{r.get('email')} · {r.get('skill_set')}",
                            }
                        )
                    else:
                        preview_rows.append(
                            {
                                "target": str(r.get("cohort_code", f"Row {row_num}")),
                                "field": "create_cohort",
                                "old_value": "—",
                                "new_value": (
                                    f"{r.get('required_skill')} · {r.get('start_date')} to {r.get('end_date')}"
                                ),
                            }
                        )
        warnings = (
            [f"{len(rejected)} invalid row(s) found. Select 'Run valid rows only' to proceed."] if rejected else []
        )
        payload = {
            "operation": operation,
            "entity": entity,
            "rows": rows_input,
            "reason": reason,
        }
        return {
            "action_name": f"Bulk {operation.replace('_', ' ').title()}",
            "target_ids": [f"{entity}:batch:{len(rows_input)}"],
            "consequence_summary": (
                f"Create {len(valid_rows)} valid {entity}(s) out of {len(rows_input)} staged row(s) "
                f"in chunks of {settings.bulk_chunk_size}."
                + (f" ({len(rejected)} invalid row(s) listed below.)" if rejected else "")
            ),
            "warnings": warnings,
            "preview_rows": preview_rows,
            "total_count": len(rows_input),
            "filter_summary": f"Supplied batch of {len(rows_input)} row(s)",
            "snapshot_id": None,
            "payload_hash": snapshot_repo.compute_payload_hash(payload),
            "blocked_count": len(rejected),
            "batch_info": None,
            "metadata": {
                "staged_operation": "create",
                "valid_count": len(valid_rows),
                "invalid_count": len(rejected),
                "invalid_rows": rejected[:50],
            },
        }

    # All non-create operations require a snapshot_id
    if not snapshot_id:
        raise BulkValidationError(
            "VALIDATION_ERROR",
            "propose_bulk_change requires a snapshot_id returned by select_records.",
        )

    snapshot = await snapshot_repo.get_snapshot(conn, snapshot_id, user_id=caller.user_id)
    if snapshot is None:
        raise BulkValidationError("NOT_FOUND", f"Snapshot {snapshot_id} not found for this user.")
    if str(snapshot["entity"]) != entity:
        raise BulkValidationError(
            "VALIDATION_ERROR",
            f"Snapshot entity '{snapshot['entity']}' does not match requested entity '{entity}'.",
        )

    # Freshness reconciliation check
    is_fresh, live_count, live_hash = await verify_snapshot_freshness(conn, caller, snapshot)
    if not is_fresh:
        raise BulkValidationError(
            "STALE_SNAPSHOT",
            f"Snapshot is stale (was {snapshot['total_count']} rows, now {live_count} rows or records modified). "
            "Re-run select_records before proposing.",
            {"snapshot_count": snapshot["total_count"], "live_count": live_count, "live_hash": live_hash},
        )

    snap_total = int(snapshot["total_count"])
    snap_ids = list(snapshot.get("record_ids") or [])
    filters_used = dict(snapshot.get("filters") or {})

    # Unfiltered destructive scope confirmation requirement (Section 4 & 7)
    is_unfiltered_destructive = (
        operation in {"soft_delete", "hard_delete"}
        and not any(v is not None for k, v in filters_used.items() if k not in {"include_deleted", "only_deleted"})
        and not scope_confirmed
    )
    if is_unfiltered_destructive and snap_total > 0:
        raise BulkValidationError(
            "SCOPE_CONFIRMATION_REQUIRED",
            f"This unfiltered {operation} targets ALL {snap_total} {entity}(s). "
            "Show this exact count to the user and ask them to confirm the scope before creating the card.",
            {"total_count": snap_total, "entity": entity, "filter_summary": snapshot.get("filter_summary")},
        )

    # Slice handling for > role limit (e.g., 12,000 or 50,000 rows)
    if batch_limit is not None:
        if batch_limit < 1 or batch_limit > max_rows:
            raise BulkValidationError(
                "BATCH_LIMIT_EXCEEDED",
                f"batch_limit must be between 1 and {max_rows} for role {caller.role.value}.",
            )
        target_ids = snap_ids[batch_offset : batch_offset + batch_limit]
        batch_info = (
            f"Batch slice rows {batch_offset + 1}–{batch_offset + len(target_ids)} of {snap_total} total matching rows"
        )
    elif snap_total > max_rows:
        num_batches = math.ceil(snap_total / max_rows)
        raise BulkValidationError(
            "BATCH_LIMIT_EXCEEDED",
            f"Selection has {snap_total} {entity}(s), exceeding your per-approval limit of {max_rows}. "
            f"Split into {num_batches} approvals using batch_offset/batch_limit (max {max_rows} each).",
            {
                "total_count": snap_total,
                "max_rows_per_approval": max_rows,
                "recommended_batches": num_batches,
            },
        )
    else:
        target_ids = snap_ids
        batch_info = None

    # Overlap check against active bulk jobs
    if target_ids:
        overlap = await bulk_repo.find_overlapping_active_job(conn, entity=entity, entity_ids=target_ids)
        if overlap is not None:
            raise BulkValidationError(
                "CONFLICT",
                f"Active bulk job {overlap['job_id']} ({overlap['operation']}) is already touching one or more "
                "selected records. Wait for it to finish before starting another job.",
                {"blocking_job_id": str(overlap["job_id"])},
            )

    # Operation-specific validation
    if operation == "change_cohort_status":
        target_status = str(values.get("status", "")).strip().upper()
        if target_status not in ALL_COHORT_STATUSES:
            raise BulkValidationError("VALIDATION_ERROR", f"Invalid cohort status '{target_status}'.")
        if caller.role == Role.COACH and target_status not in COACH_ALLOWED_COHORT_STATUSES:
            raise BulkValidationError(
                "FORBIDDEN",
                f"Coaches may only set status to ACTIVE, COMPLETED, or CANCELLED (got {target_status}).",
            )
    elif operation == "hard_delete":
        if caller.role != Role.ADMIN:
            raise BulkValidationError("FORBIDDEN", "Hard delete is restricted to Administrators only.")
    elif operation == "extend_dates":
        days = int(values.get("days") or 0)
        months = int(values.get("months") or 0)
        years = int(values.get("years") or 0)
        if days == 0 and months == 0 and years == 0:
            raise BulkValidationError("VALIDATION_ERROR", "extend_dates requires non-zero days, months, or years.")

    # Build first 20 preview rows (old -> new) + blocked counts
    preview_rows = []
    warnings = []
    blocked_count = 0
    sample_target_ids = target_ids[:20]

    if entity == "trainer" and sample_target_ids:
        include_del = operation in {"hard_delete", "restore"}
        sample_records = await trainer_repo.search_trainers_scoped(
            conn, caller, ids=sample_target_ids, include_deleted=include_del, limit=20
        )
        for tr in sample_records:
            label = f"{tr['name']} (#{tr['trainer_id']})"
            if operation == "soft_delete":
                open_cnt = int(tr.get("open_cohort_count") or 0)
                if open_cnt > 0:
                    blocked_count += 1
                    preview_rows.append(
                        {
                            "target": label,
                            "field": "soft_delete",
                            "old_value": f"active ({open_cnt} open cohorts)",
                            "new_value": "BLOCKED — has open cohorts",
                        }
                    )
                else:
                    preview_rows.append(
                        {
                            "target": label,
                            "field": "deleted_at",
                            "old_value": "active",
                            "new_value": "soft-deleted (restorable)",
                        }
                    )
            elif operation == "hard_delete":
                hist_cnt = await trainer_repo.count_trainer_cohort_history(conn, int(tr["trainer_id"]))
                if tr.get("deleted_at") is None:
                    blocked_count += 1
                    preview_rows.append(
                        {
                            "target": label,
                            "field": "hard_delete",
                            "old_value": "active",
                            "new_value": "BLOCKED — soft-delete first",
                        }
                    )
                elif hist_cnt > 0:
                    blocked_count += 1
                    preview_rows.append(
                        {
                            "target": label,
                            "field": "hard_delete",
                            "old_value": f"{hist_cnt} cohort history row(s)",
                            "new_value": "BLOCKED — ON DELETE RESTRICT",
                        }
                    )
                else:
                    preview_rows.append(
                        {
                            "target": label,
                            "field": "hard_delete",
                            "old_value": "soft-deleted",
                            "new_value": "PERMANENTLY DELETED",
                        }
                    )
            elif operation == "restore":
                preview_rows.append(
                    {
                        "target": label,
                        "field": "deleted_at",
                        "old_value": "soft-deleted",
                        "new_value": "active (restored)",
                    }
                )
            elif operation == "extend_dates":
                cur_till = tr.get("available_till")
                new_till = (
                    compute_extended_date(
                        cur_till,
                        days=int(values.get("days") or 0),
                        months=int(values.get("months") or 0),
                        years=int(values.get("years") or 0),
                    )
                    if isinstance(cur_till, date)
                    else cur_till
                )
                preview_rows.append(
                    {
                        "target": label,
                        "field": "available_till",
                        "old_value": str(cur_till),
                        "new_value": str(new_till),
                    }
                )
            elif operation == "update_trainers":
                for k, v in values.items():
                    if k in {
                        "skill_set",
                        "experience_years",
                        "available_from",
                        "available_till",
                        "max_workload",
                        "name",
                    }:
                        preview_rows.append(
                            {
                                "target": label,
                                "field": k,
                                "old_value": str(tr.get(k, "—")),
                                "new_value": str(v),
                            }
                        )
                        if len(preview_rows) >= 20:
                            break
            if len(preview_rows) >= 20:
                break
        if operation == "hard_delete":
            warnings.append(
                "This action CANNOT be undone. Only soft-deleted trainers with zero cohort history are deleted."
            )
        if blocked_count > 0:
            warnings.append(
                f"{blocked_count} row(s) in the preview sample are blocked by safety rules and will fail explicitly."
            )

    elif entity == "cohort" and sample_target_ids:
        include_del = operation in {"hard_delete", "restore"}
        sample_records = await cohort_repo.search_cohorts(
            conn, caller, ids=sample_target_ids, include_deleted=include_del, limit=20
        )
        for ch in sample_records:
            label = f"{ch['cohort_code']} (#{ch['cohort_id']})"
            if operation == "change_cohort_status":
                preview_rows.append(
                    {
                        "target": label,
                        "field": "status",
                        "old_value": str(ch.get("status")),
                        "new_value": str(values.get("status", "")).upper(),
                    }
                )
            elif operation == "soft_delete":
                preview_rows.append(
                    {
                        "target": label,
                        "field": "deleted_at",
                        "old_value": "active",
                        "new_value": "soft-deleted (restorable)",
                    }
                )
            elif operation == "restore":
                preview_rows.append(
                    {
                        "target": label,
                        "field": "deleted_at",
                        "old_value": "soft-deleted",
                        "new_value": "active (restored)",
                    }
                )
            elif operation == "extend_dates":
                cur_end = ch.get("end_date")
                new_end = (
                    compute_extended_date(
                        cur_end,
                        days=int(values.get("days") or 0),
                        months=int(values.get("months") or 0),
                        years=int(values.get("years") or 0),
                    )
                    if isinstance(cur_end, date)
                    else cur_end
                )
                preview_rows.append(
                    {
                        "target": label,
                        "field": "end_date",
                        "old_value": str(cur_end),
                        "new_value": str(new_end),
                    }
                )
            elif operation == "update_cohorts":
                for k, v in values.items():
                    if k in {
                        "service_line",
                        "stream",
                        "required_skill",
                        "trainee_count",
                        "start_date",
                        "end_date",
                        "location",
                        "vertical",
                    }:
                        preview_rows.append(
                            {
                                "target": label,
                                "field": k,
                                "old_value": str(ch.get(k, "—")),
                                "new_value": str(v),
                            }
                        )
                        if len(preview_rows) >= 20:
                            break
            if len(preview_rows) >= 20:
                break

    action_label = f"Bulk {operation.replace('_', ' ').title()} ({entity})"
    filter_summary = str(snapshot.get("filter_summary") or f"All non-deleted {entity}s")
    if batch_info:
        filter_summary = f"{filter_summary} [{batch_info}]"
    if snap_total == 0:
        consequence = f"0 matching {entity}(s) found for filter '{filter_summary}'. Nothing will be modified."
    else:
        consequence = (
            f"{operation.replace('_', ' ').title()} {len(target_ids)} {entity}(s) "
            f"(filter: {filter_summary}). Runs in chunks of {settings.bulk_chunk_size}."
        )
    if reason:
        consequence += f" Reason: {reason}."

    # Section 4.4 / Failure 6: compute scope_total_count so card flags silent narrowing in red
    scope_total_count: int | None = None
    if entity == "trainer":
        scope_total_count = await trainer_repo.count_trainers_filtered(conn, caller)
    elif entity == "cohort":
        scope_total_count = await cohort_repo.count_cohorts_filtered(conn, caller)

    canonical_payload = {
        "operation": operation,
        "entity": entity,
        "snapshot_id": snapshot_id,
        "content_hash": str(snapshot["content_hash"]),
        "values": values,
        "batch_offset": batch_offset,
        "batch_limit": batch_limit,
        "target_count": len(target_ids),
        "reason": reason,
    }
    return {
        "action_name": action_label,
        "target_ids": [f"{entity}:{tid}" for tid in target_ids[:20]]
        + ([f"...+{len(target_ids) - 20} more"] if len(target_ids) > 20 else []),
        "consequence_summary": consequence,
        "warnings": warnings,
        "preview_rows": preview_rows[:20],
        "total_count": len(target_ids),
        "filter_summary": filter_summary,
        "snapshot_id": snapshot_id,
        "payload_hash": snapshot_repo.compute_payload_hash(canonical_payload),
        "blocked_count": blocked_count,
        "batch_info": batch_info,
        "metadata": {
            "staged_operation": operation,
            "scope_total_count": scope_total_count,
        },
    }


class BulkJobEngine:
    """Chunked, resumable, lock-ordered execution engine backed by chatbot.bulk_job & bulk_job_item."""

    def __init__(self, db: DatabaseManager, settings: Settings) -> None:
        self._db = db
        self._settings = settings

    async def execute_from_hitl(
        self,
        *,
        caller: CallerContext,
        hitl_row: dict[str, Any],
        args: dict[str, Any],
        request_id: str | None = None,
        progress_cb: ProgressCallback | None = None,
    ) -> dict[str, Any]:
        assert self._db.app_pool is not None
        operation = str(args["operation"])
        entity = str(args["entity"])
        check_bulk_role_access(caller, entity, operation)

        snapshot_id = str(args["snapshot_id"]) if args.get("snapshot_id") else None
        chunk_size = self._settings.bulk_chunk_size
        values = dict(args.get("values") or {})
        rows_input = list(args.get("rows") or [])
        batch_offset = int(args.get("batch_offset") or 0)
        batch_limit = int(args["batch_limit"]) if args.get("batch_limit") is not None else None
        thread_id = str(hitl_row["thread_id"])
        hitl_id = str(hitl_row["hitl_id"])
        payload_hash = str(hitl_row.get("payload_hash") or snapshot_repo.compute_payload_hash(args))

        # 1. Create job & materialize item rows
        async with rls_transaction(
            self._db.app_pool, caller, set_chatbot_role=self._settings.db_set_chatbot_role, access="write"
        ) as conn:
            target_ids: list[int] = []
            if snapshot_id:
                snapshot = await snapshot_repo.get_snapshot(conn, snapshot_id, user_id=caller.user_id)
                if snapshot is None:
                    raise BulkValidationError("NOT_FOUND", "Snapshot expired or not found.")
                is_fresh, live_count, _ = await verify_snapshot_freshness(conn, caller, snapshot)
                if not is_fresh:
                    raise BulkValidationError(
                        "STALE_SNAPSHOT",
                        f"Snapshot became stale before execution (expected {snapshot['total_count']}, "
                        f"now {live_count}). Rebuild the confirmation card.",
                    )
                snap_ids = list(snapshot.get("record_ids") or [])
                target_ids = (
                    snap_ids[batch_offset : batch_offset + batch_limit] if batch_limit is not None else snap_ids
                )

            total_rows = len(rows_input) if operation in {"create_trainers", "create_cohorts"} else len(target_ids)
            job = await bulk_repo.create_bulk_job(
                conn,
                hitl_id=hitl_id,
                snapshot_id=snapshot_id,
                thread_id=thread_id,
                user_id=caller.user_id,
                actor_role=caller.role.value,
                entity=entity,
                operation=operation,
                payload={"args": args, "values": values},
                content_hash=payload_hash,
                chunk_size=chunk_size,
                total_rows=total_rows,
            )
            job_id = str(job["job_id"])

            items_to_insert: list[dict[str, Any]] = []
            if operation in {"create_trainers", "create_cohorts"}:
                for idx, row_data in enumerate(rows_input):
                    chunk_idx = idx // chunk_size
                    items_to_insert.append(
                        {
                            "job_id": job_id,
                            "chunk_index": chunk_idx,
                            "row_index": idx,
                            "entity_id": None,
                            "idempotency_key": f"{job_id}:c{chunk_idx}:r{idx}",
                            "proposed_values": row_data,
                        }
                    )
            else:
                for idx, eid in enumerate(target_ids):
                    chunk_idx = idx // chunk_size
                    items_to_insert.append(
                        {
                            "job_id": job_id,
                            "chunk_index": chunk_idx,
                            "row_index": idx,
                            "entity_id": int(eid),
                            "idempotency_key": f"{job_id}:c{chunk_idx}:r{idx}",
                            "proposed_values": values,
                        }
                    )

            for start in range(0, len(items_to_insert), 1000):
                await bulk_repo.insert_bulk_items_batch(conn, items_to_insert[start : start + 1000])

        return await self.run_job(
            caller=caller,
            job_id=job_id,
            request_id=request_id,
            progress_cb=progress_cb,
        )

    async def run_job(
        self,
        *,
        caller: CallerContext,
        job_id: str,
        request_id: str | None = None,
        progress_cb: ProgressCallback | None = None,
        max_chunks: int | None = None,
    ) -> dict[str, Any]:
        """Run or resume a bulk_job from last_committed_chunk + 1, one transaction per chunk."""
        assert self._db.app_pool is not None
        async with rls_transaction(
            self._db.app_pool, caller, set_chatbot_role=self._settings.db_set_chatbot_role, access="read"
        ) as conn:
            job = await bulk_repo.get_bulk_job(conn, job_id)
        if job is None:
            raise BulkValidationError("NOT_FOUND", f"Bulk job {job_id} not found.")
        if str(job["status"]) in {"COMPLETED", "PARTIAL_FAILURE"}:
            return dict(job)

        operation = str(job["operation"])
        entity = str(job["entity"])
        chunk_size = int(job["chunk_size"])
        total_rows = int(job["total_rows"])
        last_chunk = int(job["last_committed_chunk"])
        total_chunks = math.ceil(total_rows / chunk_size) if total_rows > 0 else 0
        access_mode: Literal["write", "hard_delete"] = "hard_delete" if operation == "hard_delete" else "write"

        chunks_done_this_call = 0
        for chunk_idx in range(last_chunk + 1, total_chunks):
            if max_chunks is not None and chunks_done_this_call >= max_chunks:
                break
            async with rls_transaction(
                self._db.app_pool,
                caller,
                set_chatbot_role=self._settings.db_set_chatbot_role,
                access=access_mode,
            ) as conn:
                items = await bulk_repo.list_chunk_items(conn, job_id=job_id, chunk_index=chunk_idx, only_pending=True)
                if items:
                    await self._process_chunk(conn, caller, entity, operation, items)
                counts = await bulk_repo.recompute_job_counts_in_tx(conn, job_id=job_id, last_committed_chunk=chunk_idx)
            chunks_done_this_call += 1
            if progress_cb is not None:
                await progress_cb(
                    {
                        "job_id": job_id,
                        "chunk_index": chunk_idx,
                        "processed": counts.get("processed_rows", 0),
                        "total": total_rows,
                        "succeeded": counts.get("succeeded_rows", 0),
                        "failed": counts.get("failed_rows", 0),
                        "skipped": counts.get("skipped_rows", 0),
                    }
                )

        # If paused early (e.g., testing crash/resume), return current state without finalizing
        if max_chunks is not None and (last_chunk + 1 + chunks_done_this_call) < total_chunks:
            async with rls_transaction(
                self._db.app_pool, caller, set_chatbot_role=self._settings.db_set_chatbot_role, access="read"
            ) as conn:
                cur_job = await bulk_repo.get_bulk_job(conn, job_id)
                return dict(cur_job or job)

        # Fresh read-back summary & single append-only audit log row
        async with rls_transaction(
            self._db.app_pool, caller, set_chatbot_role=self._settings.db_set_chatbot_role, access="write"
        ) as conn:
            final_counts = await bulk_repo.recompute_job_counts_in_tx(conn, job_id=job_id)
            failed_items = await bulk_repo.list_job_items(conn, job_id=job_id, status="FAILED", limit=50)
            final_status = "PARTIAL_FAILURE" if final_counts.get("failed_rows", 0) > 0 else "COMPLETED"
            stored_summary = {
                **final_counts,
                "failed_items": [
                    {
                        "entity_id": it.get("entity_id"),
                        "row_index": it.get("row_index"),
                        "reason": it.get("error_reason"),
                    }
                    for it in failed_items
                ],
            }
            done_job = await bulk_repo.finalize_bulk_job(
                conn, job_id=job_id, status=final_status, stored_summary=stored_summary
            )
            await audit_repo.append_audit_log(
                conn,
                actor_user_id=caller.user_id,
                actor_role=caller.role.value,
                action_type="BULK_JOB_COMPLETED",
                tool_name=operation,
                args={
                    "job_id": job_id,
                    "snapshot_id": str(job["snapshot_id"]) if job.get("snapshot_id") else None,
                    "hitl_id": str(job["hitl_id"]) if job.get("hitl_id") else None,
                    "entity": entity,
                },
                result_status=final_status,
                result_summary=stored_summary,
                thread_id=str(job["thread_id"]),
                request_id=request_id,
            )
            return done_job

    async def _process_chunk(
        self,
        conn: AsyncConnection[dict[str, Any]],
        caller: CallerContext,
        entity: str,
        operation: str,
        items: list[dict[str, Any]],
    ) -> None:
        # Lock ordering: cohorts ascending BEFORE trainers ascending, SKIP LOCKED
        entity_ids = sorted({int(it["entity_id"]) for it in items if it.get("entity_id") is not None})
        affected_trainers: set[int] = set()
        locked_cohorts: dict[int, dict[str, Any]] = {}
        locked_trainers: dict[int, dict[str, Any]] = {}

        if entity == "cohort" and entity_ids:
            locked_cohorts = await cohort_repo.lock_cohorts_ordered(
                conn,
                entity_ids,
                include_deleted=operation in {"restore", "hard_delete"},
                skip_locked=True,
            )
        elif entity == "trainer" and entity_ids:
            locked_trainers = await trainer_repo.lock_trainers_ordered(
                conn,
                entity_ids,
                include_deleted=operation in {"restore", "hard_delete"},
                skip_locked=True,
            )

        for it in items:
            item_id = int(it["item_id"])
            eid = int(it["entity_id"]) if it.get("entity_id") is not None else None
            vals = dict(it.get("proposed_values") or {})
            upd: dict[str, Any] | None = None
            try:
                async with savepoint(conn):
                    if operation == "create_trainers":
                        pw = str(vals.get("password") or "TempPass@123")
                        av_from = _parse_date(vals.get("available_from"))
                        av_till = _parse_date(vals.get("available_till"))
                        if not av_from or not av_till or av_till < av_from:
                            raise ValueError("Invalid available_from / available_till dates")
                        u = await user_repo.create_user_row(
                            conn,
                            name=str(vals["name"]),
                            email=str(vals["email"]),
                            password_hash=hash_password(pw),
                            role=Role.TRAINER.value,
                            updated_by=caller.user_id,
                        )
                        tr = await trainer_repo.create_trainer_row(
                            conn,
                            user_id=int(u["user_id"]),
                            skill_set=str(vals["skill_set"]),
                            experience_years=float(vals.get("experience_years") or 0.0),
                            available_from=av_from,
                            available_till=av_till,
                            max_workload=int(vals.get("max_workload") or 5),
                            updated_by=caller.user_id,
                        )
                        await bulk_repo.mark_item_result(
                            conn,
                            item_id=item_id,
                            status="SUCCEEDED",
                            entity_id=int(tr["trainer_id"]),
                            result_state=serialize_row(tr),
                        )

                    elif operation == "create_cohorts":
                        s_date = _parse_date(vals.get("start_date"))
                        e_date = _parse_date(vals.get("end_date"))
                        if not s_date or not e_date or e_date < s_date:
                            raise ValueError("Invalid start_date / end_date")
                        ch = await cohort_repo.insert_cohort(
                            conn,
                            cohort_code=str(vals["cohort_code"]),
                            service_line=str(vals["service_line"]),
                            stream=str(vals["stream"]),
                            required_skill=str(vals["required_skill"]),
                            trainee_count=int(vals["trainee_count"]),
                            start_date=s_date,
                            end_date=e_date,
                            location=str(vals["location"]),
                            vertical=str(vals.get("vertical") or "General"),
                            coach_user_id=(
                                caller.user_id
                                if caller.role == Role.COACH
                                else (int(vals["coach_user_id"]) if vals.get("coach_user_id") is not None else None)
                            ),
                            updated_by=caller.user_id,
                        )
                        await bulk_repo.mark_item_result(
                            conn,
                            item_id=item_id,
                            status="SUCCEEDED",
                            entity_id=int(ch["cohort_id"]),
                            result_state=serialize_row(ch),
                        )

                    elif entity == "trainer" and eid is not None:
                        cur = locked_trainers.get(eid)
                        if cur is None:
                            await bulk_repo.mark_item_result(
                                conn,
                                item_id=item_id,
                                status="SKIPPED",
                                error_reason="Trainer missing, already deleted, or locked by another job",
                            )
                            continue
                        prev = serialize_row(cur)
                        if operation == "soft_delete":
                            open_cnt = await trainer_repo.count_trainer_open_cohorts(conn, eid)
                            if open_cnt > 0:
                                await bulk_repo.mark_item_result(
                                    conn,
                                    item_id=item_id,
                                    status="FAILED",
                                    previous_state=prev,
                                    error_reason=f"Trainer has {open_cnt} open cohort(s); reassign or close first",
                                )
                                continue
                            upd = await trainer_repo.soft_delete_trainer_row(conn, eid, updated_by=caller.user_id)
                            await bulk_repo.mark_item_result(
                                conn,
                                item_id=item_id,
                                status="SUCCEEDED" if upd else "SKIPPED",
                                previous_state=prev,
                                result_state=serialize_row(upd) if upd else None,
                            )
                        elif operation == "hard_delete":
                            if cur.get("deleted_at") is None:
                                await bulk_repo.mark_item_result(
                                    conn,
                                    item_id=item_id,
                                    status="FAILED",
                                    previous_state=prev,
                                    error_reason="Trainer must be soft-deleted before hard delete",
                                )
                                continue
                            hist_cnt = await trainer_repo.count_trainer_cohort_history(conn, eid)
                            if hist_cnt > 0:
                                await bulk_repo.mark_item_result(
                                    conn,
                                    item_id=item_id,
                                    status="FAILED",
                                    previous_state=prev,
                                    error_reason=f"Trainer has {hist_cnt} cohort history row(s) (ON DELETE RESTRICT)",
                                )
                                continue
                            ok = await trainer_repo.delete_trainer_row(conn, eid)
                            await bulk_repo.mark_item_result(
                                conn,
                                item_id=item_id,
                                status="SUCCEEDED" if ok else "SKIPPED",
                                previous_state=prev,
                            )
                        elif operation == "restore":
                            upd = await trainer_repo.restore_trainer_row(conn, eid, updated_by=caller.user_id)
                            await bulk_repo.mark_item_result(
                                conn,
                                item_id=item_id,
                                status="SUCCEEDED" if upd else "SKIPPED",
                                previous_state=prev,
                                result_state=serialize_row(upd) if upd else None,
                            )
                        elif operation == "extend_dates":
                            cur_till = cur["available_till"]
                            new_till = compute_extended_date(
                                cur_till,
                                days=int(vals.get("days") or 0),
                                months=int(vals.get("months") or 0),
                                years=int(vals.get("years") or 0),
                            )
                            upd = await trainer_repo.update_trainer_fields(
                                conn, eid, available_till=new_till, updated_by=caller.user_id
                            )
                            await bulk_repo.mark_item_result(
                                conn,
                                item_id=item_id,
                                status="SUCCEEDED" if upd else "SKIPPED",
                                previous_state=prev,
                                result_state=serialize_row(upd) if upd else None,
                            )
                        elif operation == "update_trainers":
                            av_from = _parse_date(vals.get("available_from"))
                            av_till = _parse_date(vals.get("available_till"))
                            eff_from = av_from or cur["available_from"]
                            eff_till = av_till or cur["available_till"]
                            if eff_till < eff_from:
                                raise ValueError("available_till cannot be before available_from")
                            if vals.get("name") is not None:
                                await user_repo.update_user_fields(
                                    conn,
                                    int(cur["user_id"]),
                                    name=str(vals["name"]),
                                    updated_by=caller.user_id,
                                )
                            upd = await trainer_repo.update_trainer_fields(
                                conn,
                                eid,
                                skill_set=str(vals["skill_set"]) if vals.get("skill_set") is not None else None,
                                experience_years=(
                                    float(vals["experience_years"])
                                    if vals.get("experience_years") is not None
                                    else None
                                ),
                                available_from=av_from,
                                available_till=av_till,
                                max_workload=int(vals["max_workload"])
                                if vals.get("max_workload") is not None
                                else None,
                                updated_by=caller.user_id,
                            )
                            await bulk_repo.mark_item_result(
                                conn,
                                item_id=item_id,
                                status="SUCCEEDED" if upd else "SKIPPED",
                                previous_state=prev,
                                result_state=serialize_row(upd) if upd else None,
                            )

                    elif entity == "cohort" and eid is not None:
                        cur = locked_cohorts.get(eid)
                        if cur is None:
                            await bulk_repo.mark_item_result(
                                conn,
                                item_id=item_id,
                                status="SKIPPED",
                                error_reason="Cohort missing, already deleted, or locked by another job",
                            )
                            continue
                        prev = serialize_row(cur)
                        old_tid = cur.get("assigned_trainer_id")
                        if old_tid is not None:
                            affected_trainers.add(int(old_tid))
                        if operation == "soft_delete":
                            upd = await cohort_repo.soft_delete_cohort_row(conn, eid, updated_by=caller.user_id)
                            await bulk_repo.mark_item_result(
                                conn,
                                item_id=item_id,
                                status="SUCCEEDED" if upd else "SKIPPED",
                                previous_state=prev,
                                result_state=serialize_row(upd) if upd else None,
                            )
                        elif operation == "hard_delete":
                            ok = await cohort_repo.delete_cohort_row(conn, eid)
                            await bulk_repo.mark_item_result(
                                conn,
                                item_id=item_id,
                                status="SUCCEEDED" if ok else "SKIPPED",
                                previous_state=prev,
                            )
                        elif operation == "restore":
                            upd = await cohort_repo.restore_cohort_row(conn, eid, updated_by=caller.user_id)
                            await bulk_repo.mark_item_result(
                                conn,
                                item_id=item_id,
                                status="SUCCEEDED" if upd else "SKIPPED",
                                previous_state=prev,
                                result_state=serialize_row(upd) if upd else None,
                            )
                        elif operation == "change_cohort_status":
                            new_status = str(vals.get("status", "")).upper()
                            clear_trainer = new_status in {"CANCELLED", "UNASSIGNED", "PENDING"}
                            upd = await cohort_repo.update_cohort_status_only(
                                conn,
                                eid,
                                int(cur["version"]),
                                status=new_status,
                                updated_by=caller.user_id,
                                clear_trainer=clear_trainer,
                                explanation=f"Bulk status change to {new_status}" if clear_trainer else None,
                            )
                            await bulk_repo.mark_item_result(
                                conn,
                                item_id=item_id,
                                status="SUCCEEDED" if upd else "FAILED",
                                previous_state=prev,
                                result_state=serialize_row(upd) if upd else None,
                                error_reason=None if upd else "Version conflict during status update",
                            )
                        elif operation == "extend_dates":
                            if str(cur.get("status")) == "CANCELLED":
                                raise ValueError("Cannot edit dates on a CANCELLED cohort")
                            new_end = compute_extended_date(
                                cur["end_date"],
                                days=int(vals.get("days") or 0),
                                months=int(vals.get("months") or 0),
                                years=int(vals.get("years") or 0),
                            )
                            upd = await cohort_repo.update_cohort_fields(
                                conn,
                                eid,
                                int(cur["version"]),
                                service_line=str(cur["service_line"]),
                                stream=str(cur["stream"]),
                                required_skill=str(cur["required_skill"]),
                                trainee_count=int(cur["trainee_count"]),
                                start_date=cur["start_date"],
                                end_date=new_end,
                                location=str(cur["location"]),
                                vertical=str(cur.get("vertical") or "General"),
                                updated_by=caller.user_id,
                            )
                            await bulk_repo.mark_item_result(
                                conn,
                                item_id=item_id,
                                status="SUCCEEDED" if upd else "FAILED",
                                previous_state=prev,
                                result_state=serialize_row(upd) if upd else None,
                            )
                        elif operation == "assign_trainer":
                            new_tid_raw = vals.get("trainer_id")
                            if new_tid_raw is None:
                                raise ValueError("trainer_id is required for assign_trainer")
                            new_tid = int(new_tid_raw)
                            tr_row = await trainer_repo.get_trainer_by_id(conn, new_tid, for_update=True)
                            if tr_row is None:
                                raise ValueError(f"Trainer #{new_tid} not found")
                            affected_trainers.add(new_tid)
                            c_in = row_to_cohort_input(cur)
                            prev_cnt = await cohort_repo.count_completed_cohorts_before(conn, new_tid, c_in.start_date)
                            ev = evaluate_trainer(row_to_trainer_input(tr_row), c_in, prev_cnt)
                            upd = await cohort_repo.update_cohort_allocation(
                                conn,
                                eid,
                                assigned_trainer_id=new_tid,
                                status="ASSIGNED",
                                allocation_score=ev.breakdown.total_score if ev.breakdown else None,
                                allocation_explanation=str(vals.get("reason") or "Bulk trainer assignment"),
                                allocation_type="ADMIN_OVERRIDE" if caller.role == Role.ADMIN else "AUTOMATIC",
                                updated_by=caller.user_id,
                            )
                            await notification_repo.create_notification(
                                conn,
                                cohort_id=eid,
                                receiver_user_id=int(tr_row["user_id"]),
                                notification_type="COHORT_ASSIGNMENT",
                                message=f"You have been assigned to cohort {cur['cohort_code']}.",
                            )
                            await bulk_repo.mark_item_result(
                                conn,
                                item_id=item_id,
                                status="SUCCEEDED" if upd else "FAILED",
                                previous_state=prev,
                                result_state=serialize_row(upd) if upd else None,
                            )
                        elif operation == "update_cohorts":
                            s_date = _parse_date(vals.get("start_date")) or cur["start_date"]
                            e_date = _parse_date(vals.get("end_date")) or cur["end_date"]
                            if str(cur.get("status")) == "CANCELLED" and (
                                vals.get("start_date") or vals.get("end_date")
                            ):
                                raise ValueError("Cannot edit dates on a CANCELLED cohort")
                            if e_date < s_date:
                                raise ValueError("end_date cannot be before start_date")
                            upd = await cohort_repo.update_cohort_fields(
                                conn,
                                eid,
                                int(cur["version"]),
                                service_line=str(vals.get("service_line") or cur["service_line"]),
                                stream=str(vals.get("stream") or cur["stream"]),
                                required_skill=str(vals.get("required_skill") or cur["required_skill"]),
                                trainee_count=int(vals.get("trainee_count") or cur["trainee_count"]),
                                start_date=s_date,
                                end_date=e_date,
                                location=str(vals.get("location") or cur["location"]),
                                vertical=str(vals.get("vertical") or cur.get("vertical") or "General"),
                                updated_by=caller.user_id,
                            )
                            await bulk_repo.mark_item_result(
                                conn,
                                item_id=item_id,
                                status="SUCCEEDED" if upd else "FAILED",
                                previous_state=prev,
                                result_state=serialize_row(upd) if upd else None,
                            )

            except pg_errors.UniqueViolation as exc:
                await bulk_repo.mark_item_result(
                    conn,
                    item_id=item_id,
                    status="FAILED",
                    error_reason=f"Duplicate key violation: {exc.diag.message_primary or str(exc)}",
                )
            except pg_errors.ForeignKeyViolation as exc:
                await bulk_repo.mark_item_result(
                    conn,
                    item_id=item_id,
                    status="FAILED",
                    error_reason=f"Foreign key constraint blocked operation: {exc.diag.message_primary or str(exc)}",
                )
            except Exception as exc:
                await bulk_repo.mark_item_result(
                    conn,
                    item_id=item_id,
                    status="FAILED",
                    error_reason=str(exc)[:300],
                )

        # Always recompute affected trainers' workloads from open cohorts (never guess)
        if affected_trainers and operation != "hard_delete":
            await trainer_repo.recompute_trainer_workloads(conn, list(affected_trainers), caller.user_id)

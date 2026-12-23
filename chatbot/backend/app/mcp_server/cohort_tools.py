"""Cohort MCP tool implementations (search, get, create, update, status, delete)."""

from __future__ import annotations

from typing import Any

from psycopg import AsyncConnection
from psycopg import errors as pg_errors

from app.allocation.scorer import evaluate_trainer
from app.auth.models import CallerContext, Role
from app.db import cohort_repo, trainer_repo, user_repo
from app.db.transactions import savepoint
from app.guardrail.policy import assert_cohort_read_access, assert_cohort_write_access
from app.mcp_server.allocation_tools import tool_override_trainer
from app.mcp_server.schemas import (
    ChangeCohortStatusInput,
    CreateCohortInput,
    DeleteCohortInput,
    DeleteCohortsInput,
    GetCohortInput,
    OverrideCohortStatusInput,
    OverrideTrainerInput,
    RestoreCohortInput,
    SearchCohortsInput,
    ToolErrorCode,
    ToolErrorModel,
    ToolExecutionResult,
    UpdateCohortInput,
    UpdateCohortsInput,
)
from app.mcp_server.tx_helpers import (
    allocate_locked_cohort_in_tx,
    row_to_cohort_input,
    row_to_trainer_input,
    serialize_row,
)

MANUAL_ALLOWED_STATUSES = frozenset({"ACTIVE", "COMPLETED", "CANCELLED"})
ALLOCATION_ONLY_STATUSES = frozenset({"PENDING", "PROCESSING", "ASSIGNED", "UNASSIGNED"})


async def tool_search_cohorts(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: SearchCohortsInput,
) -> ToolExecutionResult:
    rows = await cohort_repo.search_cohorts(
        conn,
        caller,
        query=args.query,
        status=args.status,
        service_line=args.service_line,
        limit=args.limit,
        offset=args.offset,
    )
    total_count = await cohort_repo.count_cohorts_filtered(
        conn,
        caller,
        query=args.query,
        status=args.status,
        service_line=args.service_line,
    )
    items = [serialize_row(r) for r in rows]
    next_cursor = str(items[-1]["cohort_id"]) if items and (args.offset + len(items)) < total_count else None
    soft_del_refs = sum(1 for r in items if r.get("assigned_trainer_deleted"))
    filter_parts = [p for p in (args.query, args.status, args.service_line) if p]
    filter_summary = f"cohorts matching {', '.join(filter_parts)}" if filter_parts else "active cohorts"
    cards = [
        {
            "type": "result_table",
            "entity": "cohort",
            "total_count": total_count,
            "returned_count": len(items),
            "next_cursor": next_cursor,
            "filter_summary": filter_summary,
            "definition_used": "active_cohorts: deleted_at IS NULL, ordered by cohort_id ASC",
            "rows": items[:25],
        }
    ]
    return ToolExecutionResult(
        ok=True,
        tool_name="search_cohorts",
        data={
            "count": len(items),
            "returned_count": len(items),
            "total_count": total_count,
            "next_cursor": next_cursor,
            "cohorts_referencing_soft_deleted_trainers": soft_del_refs,
            "cohorts": items,
        },
        cards=cards,
    )


async def tool_get_cohort(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: GetCohortInput,
) -> ToolExecutionResult:
    row: dict[str, Any] | None = None
    if args.cohort_id is not None:
        row = await cohort_repo.get_cohort_by_id(conn, args.cohort_id)
    elif args.cohort_code:
        found = await cohort_repo.get_cohort_by_code(conn, args.cohort_code)
        if found:
            row = await cohort_repo.get_cohort_by_id(conn, int(found["cohort_id"]))

    if row is None:
        return ToolExecutionResult(
            ok=False,
            tool_name="get_cohort",
            error=ToolErrorModel(code=ToolErrorCode.NOT_FOUND, message="Cohort not found"),
        )

    assert_cohort_read_access(
        caller,
        coach_user_id=int(row["coach_user_id"]) if row.get("coach_user_id") is not None else None,
        assigned_trainer_id=int(row["assigned_trainer_id"]) if row.get("assigned_trainer_id") is not None else None,
    )
    serialized = serialize_row(row)
    return ToolExecutionResult(
        ok=True,
        tool_name="get_cohort",
        data={"cohort": serialized},
        cards=[{"type": "cohort", "cohort": serialized}],
    )


async def tool_create_cohort(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: CreateCohortInput,
) -> ToolExecutionResult:
    if caller.role not in {Role.ADMIN, Role.COACH}:
        return ToolExecutionResult(
            ok=False,
            tool_name="create_cohort",
            error=ToolErrorModel(code=ToolErrorCode.FORBIDDEN, message="Only ADMIN or COACH can create cohorts"),
        )

    existing = await cohort_repo.get_cohort_by_code(conn, args.cohort_code)
    if existing is not None:
        return ToolExecutionResult(
            ok=False,
            tool_name="create_cohort",
            error=ToolErrorModel(
                code=ToolErrorCode.CONFLICT,
                message=f"Cohort code '{args.cohort_code}' already exists",
            ),
        )

    # Section 12.1: Explicit Cohort Owner Choice — NEVER default to any Coach or Admin
    target_coach_id: int | None
    if caller.role == Role.COACH:
        if args.coach_user_id is not None and args.coach_user_id != caller.user_id:
            return ToolExecutionResult(
                ok=False,
                tool_name="create_cohort",
                error=ToolErrorModel(
                    code=ToolErrorCode.FORBIDDEN,
                    message="Coaches can only create cohorts assigned to themselves.",
                ),
            )
        target_coach_id = caller.user_id
    else:
        if args.leave_unassigned:
            target_coach_id = None
        elif args.coach_user_id is None:
            coaches = await user_repo.list_active_coaches_with_counts(conn, limit=100)
            return ToolExecutionResult(
                ok=False,
                tool_name="create_cohort",
                error=ToolErrorModel(
                    code=ToolErrorCode.VALIDATION_ERROR,
                    message="Please choose a Coach owner or explicitly select 'Leave unassigned'.",
                ),
                data={"coaches": coaches},
                cards=[{"type": "coach_selector", "coaches": coaches}],
            )
        else:
            coach_row = await user_repo.get_user_by_id(conn, args.coach_user_id)
            if coach_row is None or not coach_row.get("active", True):
                return ToolExecutionResult(
                    ok=False,
                    tool_name="create_cohort",
                    error=ToolErrorModel(
                        code=ToolErrorCode.NOT_FOUND,
                        message=f"Active Coach #{args.coach_user_id} not found.",
                    ),
                )
            coach_roles = await user_repo.get_user_roles(conn, args.coach_user_id, str(coach_row["role"]))
            if Role.COACH not in coach_roles:
                return ToolExecutionResult(
                    ok=False,
                    tool_name="create_cohort",
                    error=ToolErrorModel(
                        code=ToolErrorCode.VALIDATION_ERROR,
                        message=f"User #{args.coach_user_id} does not hold the COACH role.",
                    ),
                )
            target_coach_id = args.coach_user_id

    try:
        async with savepoint(conn):
            inserted = await cohort_repo.insert_cohort(
                conn,
                cohort_code=args.cohort_code,
                service_line=args.service_line,
                stream=args.stream,
                required_skill=args.required_skill,
                trainee_count=args.trainee_count,
                start_date=args.start_date,
                end_date=args.end_date,
                location=args.location,
                vertical=args.vertical,
                coach_user_id=target_coach_id,
                updated_by=caller.user_id,
            )
    except pg_errors.UniqueViolation:
        return ToolExecutionResult(
            ok=False,
            tool_name="create_cohort",
            error=ToolErrorModel(
                code=ToolErrorCode.CONFLICT,
                message=f"Cohort code '{args.cohort_code}' already exists",
            ),
        )

    locked = await cohort_repo.get_cohort_by_id(conn, int(inserted["cohort_id"]), for_update=True)
    assert locked is not None
    allocated, winner_eval = await allocate_locked_cohort_in_tx(conn, locked, caller)
    serialized = serialize_row(allocated)
    cards: list[dict[str, Any]] = [{"type": "cohort", "cohort": serialized}]
    if winner_eval and winner_eval.breakdown:
        cards.append(
            {
                "type": "score_breakdown",
                "cohort_id": allocated["cohort_id"],
                "cohort_code": allocated["cohort_code"],
                "trainer_id": winner_eval.trainer.trainer_id,
                "trainer_name": winner_eval.trainer.name,
                "breakdown": {
                    "skill_score": winner_eval.breakdown.skill_score,
                    "availability_score": winner_eval.breakdown.availability_score,
                    "workload_score": winner_eval.breakdown.workload_score,
                    "experience_score": winner_eval.breakdown.experience_score,
                    "previous_cohorts_score": winner_eval.breakdown.previous_cohorts_score,
                    "total_score": winner_eval.breakdown.total_score,
                    "explanation": winner_eval.breakdown.explanation,
                },
            }
        )
    return ToolExecutionResult(
        ok=True,
        tool_name="create_cohort",
        data={"cohort": serialized},
        cards=cards,
    )


async def tool_update_cohort(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: UpdateCohortInput,
) -> ToolExecutionResult:
    locked = await cohort_repo.get_cohort_by_id(conn, args.cohort_id, for_update=True)
    if locked is None:
        return ToolExecutionResult(
            ok=False,
            tool_name="update_cohort",
            error=ToolErrorModel(code=ToolErrorCode.NOT_FOUND, message=f"Cohort #{args.cohort_id} not found"),
        )

    assert_cohort_write_access(caller, int(locked["coach_user_id"]))

    if int(locked["version"]) != args.expected_version:
        return ToolExecutionResult(
            ok=False,
            tool_name="update_cohort",
            error=ToolErrorModel(
                code=ToolErrorCode.CONFLICT,
                message="Cohort was changed by someone else. Review fresh data before updating.",
                details={"fresh_cohort": serialize_row(locked)},
            ),
        )

    new_service_line = args.service_line or str(locked["service_line"])
    new_stream = args.stream or str(locked["stream"])
    new_skill = args.required_skill or str(locked["required_skill"])
    new_count = args.trainee_count if args.trainee_count is not None else int(locked["trainee_count"])
    new_start = args.start_date or locked["start_date"]
    new_end = args.end_date or locked["end_date"]
    new_location = args.location or str(locked["location"])
    new_vertical = args.vertical or str(locked.get("vertical") or "General")

    if new_end < new_start:
        return ToolExecutionResult(
            ok=False,
            tool_name="update_cohort",
            error=ToolErrorModel(code=ToolErrorCode.VALIDATION_ERROR, message="end_date cannot be before start_date"),
        )

    criteria_changed = (
        new_skill.strip().lower() != str(locked["required_skill"]).strip().lower()
        or new_start != locked["start_date"]
        or new_end != locked["end_date"]
    )

    updated = await cohort_repo.update_cohort_fields(
        conn,
        args.cohort_id,
        args.expected_version,
        service_line=new_service_line,
        stream=new_stream,
        required_skill=new_skill,
        trainee_count=new_count,
        start_date=new_start,
        end_date=new_end,
        location=new_location,
        vertical=new_vertical,
        updated_by=caller.user_id,
    )
    if updated is None:
        fresh = await cohort_repo.get_cohort_by_id(conn, args.cohort_id)
        return ToolExecutionResult(
            ok=False,
            tool_name="update_cohort",
            error=ToolErrorModel(
                code=ToolErrorCode.CONFLICT,
                message="Cohort was changed by someone else.",
                details={"fresh_cohort": serialize_row(fresh) if fresh else None},
            ),
        )

    reallocated = False
    assigned_tid = locked.get("assigned_trainer_id")
    if criteria_changed and assigned_tid is not None:
        locked_trainer = await trainer_repo.get_trainer_by_id(conn, int(assigned_tid), for_update=True)
        if locked_trainer is not None:
            # Temporarily simulate workload - 1? TrainMate CohortService evaluates currentTrainer directly
            prev_cnt = await cohort_repo.count_completed_cohorts_before(conn, int(assigned_tid), new_start)
            ev = evaluate_trainer(row_to_trainer_input(locked_trainer), row_to_cohort_input(updated), prev_cnt)
            # Ignore max-workload check when trainer is already assigned to this cohort
            skill_or_date_ineligible = not ev.eligible and "maximum workload" not in (ev.ineligibility_reason or "")
            if skill_or_date_ineligible:
                await trainer_repo.adjust_trainer_workload(conn, int(assigned_tid), -1, caller.user_id)
                await cohort_repo.update_cohort_status_only(
                    conn,
                    args.cohort_id,
                    int(updated["version"]),
                    status="PENDING",
                    updated_by=caller.user_id,
                    clear_trainer=True,
                    explanation="Criteria updated; reallocating trainer",
                )
                relocked = await cohort_repo.get_cohort_by_id(conn, args.cohort_id, for_update=True)
                assert relocked is not None
                updated, _ = await allocate_locked_cohort_in_tx(conn, relocked, caller)
                reallocated = True

    refreshed = await cohort_repo.get_cohort_by_id(conn, args.cohort_id)
    serialized = serialize_row(refreshed or updated)
    return ToolExecutionResult(
        ok=True,
        tool_name="update_cohort",
        data={"cohort": serialized, "reallocated": reallocated},
        cards=[{"type": "cohort", "cohort": serialized}],
    )


async def tool_change_cohort_status(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: ChangeCohortStatusInput,
) -> ToolExecutionResult:
    target_status = args.status.strip().upper()
    if target_status in ALLOCATION_ONLY_STATUSES:
        return ToolExecutionResult(
            ok=False,
            tool_name="change_cohort_status",
            error=ToolErrorModel(
                code=ToolErrorCode.VALIDATION_ERROR,
                message=(
                    f"Status '{target_status}' cannot be set manually. "
                    "Use run_allocation, reallocate_cohort, or override_trainer instead."
                ),
            ),
        )
    if target_status not in MANUAL_ALLOWED_STATUSES:
        return ToolExecutionResult(
            ok=False,
            tool_name="change_cohort_status",
            error=ToolErrorModel(
                code=ToolErrorCode.VALIDATION_ERROR,
                message=f"Invalid status '{target_status}'. Allowed manual statuses: ACTIVE, COMPLETED, CANCELLED.",
            ),
        )

    locked = await cohort_repo.get_cohort_by_id(conn, args.cohort_id, for_update=True)
    if locked is None:
        return ToolExecutionResult(
            ok=False,
            tool_name="change_cohort_status",
            error=ToolErrorModel(code=ToolErrorCode.NOT_FOUND, message=f"Cohort #{args.cohort_id} not found"),
        )

    assert_cohort_write_access(caller, int(locked["coach_user_id"]))

    expected_version = args.expected_version if args.expected_version is not None else int(locked["version"])
    if int(locked["version"]) != expected_version:
        return ToolExecutionResult(
            ok=False,
            tool_name="change_cohort_status",
            error=ToolErrorModel(
                code=ToolErrorCode.CONFLICT,
                message="Cohort was changed by someone else.",
                details={"fresh_cohort": serialize_row(locked)},
            ),
        )

    old_status = str(locked["status"]).upper()
    if target_status == "CANCELLED" and old_status != "CANCELLED":
        assigned_tid = locked.get("assigned_trainer_id")
        if assigned_tid is not None:
            locked_t = await trainer_repo.get_trainer_by_id(conn, int(assigned_tid), for_update=True)
            if locked_t is not None:
                await trainer_repo.adjust_trainer_workload(conn, int(assigned_tid), -1, caller.user_id)
        updated = await cohort_repo.update_cohort_status_only(
            conn,
            args.cohort_id,
            expected_version,
            status="CANCELLED",
            updated_by=caller.user_id,
            clear_trainer=True,
            explanation="Cancelled - Trainer released",
        )
    else:
        updated = await cohort_repo.update_cohort_status_only(
            conn,
            args.cohort_id,
            expected_version,
            status=target_status,
            updated_by=caller.user_id,
            clear_trainer=False,
        )

    if updated is None:
        fresh = await cohort_repo.get_cohort_by_id(conn, args.cohort_id)
        return ToolExecutionResult(
            ok=False,
            tool_name="change_cohort_status",
            error=ToolErrorModel(
                code=ToolErrorCode.CONFLICT,
                message="Cohort was changed by someone else.",
                details={"fresh_cohort": serialize_row(fresh) if fresh else None},
            ),
        )

    refreshed = await cohort_repo.get_cohort_by_id(conn, args.cohort_id)
    serialized = serialize_row(refreshed or updated)
    return ToolExecutionResult(
        ok=True,
        tool_name="change_cohort_status",
        data={"cohort": serialized},
        cards=[{"type": "cohort", "cohort": serialized}],
    )


async def tool_delete_cohort(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: DeleteCohortInput,
) -> ToolExecutionResult:
    if caller.role != Role.ADMIN:
        return ToolExecutionResult(
            ok=False,
            tool_name="delete_cohort",
            error=ToolErrorModel(code=ToolErrorCode.FORBIDDEN, message="Only ADMIN can delete cohorts"),
        )

    locked = await cohort_repo.get_cohort_by_id(conn, args.cohort_id, for_update=True)
    if locked is None:
        return ToolExecutionResult(
            ok=False,
            tool_name="delete_cohort",
            error=ToolErrorModel(code=ToolErrorCode.NOT_FOUND, message=f"Cohort #{args.cohort_id} not found"),
        )

    if args.expected_version is not None and int(locked["version"]) != args.expected_version:
        return ToolExecutionResult(
            ok=False,
            tool_name="delete_cohort",
            error=ToolErrorModel(
                code=ToolErrorCode.CONFLICT,
                message="Cohort was changed by someone else.",
                details={"fresh_cohort": serialize_row(locked)},
            ),
        )

    assigned_tid = locked.get("assigned_trainer_id")
    soft_deleted = await cohort_repo.soft_delete_cohort_row(conn, args.cohort_id, updated_by=caller.user_id)
    if assigned_tid is not None and soft_deleted is not None:
        await trainer_repo.recompute_trainer_workloads(conn, [int(assigned_tid)], caller.user_id)

    return ToolExecutionResult(
        ok=soft_deleted is not None,
        tool_name="delete_cohort",
        data={
            "deleted": soft_deleted is not None,
            "soft_deleted": soft_deleted is not None,
            "cohort_id": args.cohort_id,
            "cohort_code": locked["cohort_code"],
            "released_trainer_id": assigned_tid,
            "deleted_at": soft_deleted["deleted_at"].isoformat()
            if soft_deleted and soft_deleted.get("deleted_at")
            else None,
        },
    )


async def tool_override_cohort_status(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: OverrideCohortStatusInput,
) -> ToolExecutionResult:
    """Admin-only status override supporting all 7 statuses with consistency & audit."""
    if caller.role != Role.ADMIN:
        return ToolExecutionResult(
            ok=False,
            tool_name="override_cohort_status",
            error=ToolErrorModel(code=ToolErrorCode.FORBIDDEN, message="Only ADMIN can override cohort status"),
        )
    reason = args.reason.strip()
    if not reason:
        return ToolExecutionResult(
            ok=False,
            tool_name="override_cohort_status",
            error=ToolErrorModel(code=ToolErrorCode.VALIDATION_ERROR, message="A written reason is required"),
        )

    locked = await cohort_repo.get_cohort_by_id(conn, args.cohort_id, for_update=True)
    if locked is None:
        return ToolExecutionResult(
            ok=False,
            tool_name="override_cohort_status",
            error=ToolErrorModel(code=ToolErrorCode.NOT_FOUND, message=f"Cohort #{args.cohort_id} not found"),
        )

    expected_version = args.expected_version if args.expected_version is not None else int(locked["version"])
    if int(locked["version"]) != expected_version:
        return ToolExecutionResult(
            ok=False,
            tool_name="override_cohort_status",
            error=ToolErrorModel(
                code=ToolErrorCode.CONFLICT,
                message="Cohort was changed by someone else.",
                details={"fresh_cohort": serialize_row(locked)},
            ),
        )

    old_status = str(locked["status"]).upper()
    target_status = args.status
    assigned_tid = locked.get("assigned_trainer_id")

    # Moving to ASSIGNED requires an existing trainer or explicit trainer_id (delegated to override_trainer)
    if target_status == "ASSIGNED" and assigned_tid is None:
        if args.trainer_id is None:
            return ToolExecutionResult(
                ok=False,
                tool_name="override_cohort_status",
                error=ToolErrorModel(
                    code=ToolErrorCode.VALIDATION_ERROR,
                    message="Cohort has no trainer. Provide trainer_id to assign via Admin override.",
                ),
            )
        return await tool_override_trainer(
            conn,
            caller,
            OverrideTrainerInput(cohort_id=args.cohort_id, new_trainer_id=args.trainer_id, reason=reason),
        )

    # Moving an assigned cohort to UNASSIGNED, PENDING, PROCESSING, or CANCELLED releases the trainer
    release_statuses = {"UNASSIGNED", "PENDING", "PROCESSING", "CANCELLED"}
    should_release = target_status in release_statuses and assigned_tid is not None
    if should_release and assigned_tid is not None:
        locked_t = await trainer_repo.get_trainer_by_id(conn, int(assigned_tid), for_update=True)
        if locked_t is not None:
            await trainer_repo.adjust_trainer_workload(conn, int(assigned_tid), -1, caller.user_id)

    # Moving a cancelled cohort back to a live status does not restore a trainer
    updated = await cohort_repo.update_cohort_status_only(
        conn,
        args.cohort_id,
        expected_version,
        status=target_status,
        updated_by=caller.user_id,
        clear_trainer=should_release,
        explanation=reason if should_release else None,
    )
    if updated is None:
        fresh = await cohort_repo.get_cohort_by_id(conn, args.cohort_id)
        return ToolExecutionResult(
            ok=False,
            tool_name="override_cohort_status",
            error=ToolErrorModel(
                code=ToolErrorCode.CONFLICT,
                message="Cohort was changed by someone else.",
                details={"fresh_cohort": serialize_row(fresh) if fresh else None},
            ),
        )

    refreshed = await cohort_repo.get_cohort_by_id(conn, args.cohort_id)
    serialized = serialize_row(refreshed or updated)
    return ToolExecutionResult(
        ok=True,
        tool_name="override_cohort_status",
        data={
            "cohort": serialized,
            "old_status": old_status,
            "new_status": target_status,
            "reason": reason,
            "released_trainer_id": assigned_tid if should_release else None,
        },
        cards=[{"type": "cohort", "cohort": serialized}],
    )


async def tool_update_cohorts(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: UpdateCohortsInput,
) -> ToolExecutionResult:
    """Bulk update cohorts in one transaction with post-commit re-read."""
    if caller.role not in {Role.ADMIN, Role.COACH}:
        return ToolExecutionResult(
            ok=False,
            tool_name="update_cohorts",
            error=ToolErrorModel(code=ToolErrorCode.FORBIDDEN, message="Only ADMIN or COACH can update cohorts"),
        )
    updated_rows: list[dict[str, Any]] = []
    for entry in args.updates:
        locked = await cohort_repo.get_cohort_by_id(conn, entry.cohort_id, for_update=True)
        if locked is None:
            return ToolExecutionResult(
                ok=False,
                tool_name="update_cohorts",
                error=ToolErrorModel(code=ToolErrorCode.NOT_FOUND, message=f"Cohort #{entry.cohort_id} not found"),
            )
        assert_cohort_write_access(caller, int(locked["coach_user_id"]))
        expected_version = entry.expected_version if entry.expected_version is not None else int(locked["version"])
        res = await tool_update_cohort(
            conn,
            caller,
            UpdateCohortInput(
                cohort_id=entry.cohort_id,
                expected_version=expected_version,
                service_line=entry.service_line,
                stream=entry.stream,
                required_skill=entry.required_skill,
                trainee_count=entry.trainee_count,
                start_date=entry.start_date,
                end_date=entry.end_date,
                location=entry.location,
                vertical=entry.vertical,
            ),
        )
        if not res.ok:
            return res
        if res.data and isinstance(res.data.get("cohort"), dict):
            updated_rows.append(res.data["cohort"])

    return ToolExecutionResult(
        ok=True,
        tool_name="update_cohorts",
        data={"count": len(updated_rows), "cohorts": updated_rows},
        cards=[{"type": "cohort_list", "cohorts": updated_rows}] if updated_rows else [],
    )


async def tool_delete_cohorts(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: DeleteCohortsInput,
) -> ToolExecutionResult:
    """Admin-only bulk delete up to 25 cohorts in one transaction."""
    if caller.role != Role.ADMIN:
        return ToolExecutionResult(
            ok=False,
            tool_name="delete_cohorts",
            error=ToolErrorModel(code=ToolErrorCode.FORBIDDEN, message="Only ADMIN can bulk delete cohorts"),
        )
    deleted_codes: list[str] = []
    deleted_notifs = 0
    for cid in args.cohort_ids:
        res = await tool_delete_cohort(conn, caller, DeleteCohortInput(cohort_id=cid))
        if not res.ok:
            return res
        if res.data:
            deleted_codes.append(str(res.data.get("cohort_code", cid)))
            deleted_notifs += int(res.data.get("deleted_notifications", 0))
    return ToolExecutionResult(
        ok=True,
        tool_name="delete_cohorts",
        data={
            "deleted_count": len(deleted_codes),
            "cohort_ids": args.cohort_ids,
            "cohort_codes": deleted_codes,
            "deleted_notifications": deleted_notifs,
        },
    )


async def tool_restore_cohort(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: RestoreCohortInput,
) -> ToolExecutionResult:
    """Admin-only restore of a soft-deleted cohort."""
    if caller.role != Role.ADMIN:
        return ToolExecutionResult(
            ok=False,
            tool_name="restore_cohort",
            error=ToolErrorModel(
                code=ToolErrorCode.FORBIDDEN,
                message="Role does not hold permission 'cohort:restore'.",
            ),
        )
    restored = await cohort_repo.restore_cohort_row(conn, args.cohort_id, updated_by=caller.user_id)
    if restored is None:
        return ToolExecutionResult(
            ok=False,
            tool_name="restore_cohort",
            error=ToolErrorModel(
                code=ToolErrorCode.NOT_FOUND,
                message=f"Soft-deleted cohort #{args.cohort_id} not found.",
            ),
        )
    return ToolExecutionResult(
        ok=True,
        tool_name="restore_cohort",
        data={"restored": True, "cohort_id": args.cohort_id, "cohort": serialize_row(restored)},
    )

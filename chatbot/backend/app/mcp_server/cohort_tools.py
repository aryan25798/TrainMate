"""Cohort MCP tool implementations (search, get, create, update, status, delete)."""

from __future__ import annotations

from typing import Any

from psycopg import AsyncConnection
from psycopg import errors as pg_errors

from app.allocation.scorer import evaluate_trainer
from app.auth.models import CallerContext, Role
from app.db import cohort_repo, notification_repo, trainer_repo
from app.guardrail.policy import assert_cohort_read_access, assert_cohort_write_access
from app.mcp_server.schemas import (
    ChangeCohortStatusInput,
    CreateCohortInput,
    DeleteCohortInput,
    GetCohortInput,
    SearchCohortsInput,
    ToolErrorCode,
    ToolErrorModel,
    ToolExecutionResult,
    UpdateCohortInput,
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
    items = [serialize_row(r) for r in rows]
    cards = [{"type": "cohort_list", "cohorts": items}] if items else []
    return ToolExecutionResult(
        ok=True,
        tool_name="search_cohorts",
        data={"count": len(items), "cohorts": items},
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
        coach_user_id=int(row["coach_user_id"]),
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

    try:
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
            coach_user_id=caller.user_id,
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
    if assigned_tid is not None:
        locked_t = await trainer_repo.get_trainer_by_id(conn, int(assigned_tid), for_update=True)
        if locked_t is not None:
            await trainer_repo.adjust_trainer_workload(conn, int(assigned_tid), -1, caller.user_id)

    deleted_notifs = await notification_repo.delete_notifications_by_cohort(conn, args.cohort_id)
    deleted = await cohort_repo.delete_cohort_row(conn, args.cohort_id)
    return ToolExecutionResult(
        ok=deleted,
        tool_name="delete_cohort",
        data={
            "deleted": deleted,
            "cohort_id": args.cohort_id,
            "cohort_code": locked["cohort_code"],
            "released_trainer_id": assigned_tid,
            "deleted_notifications": deleted_notifs,
        },
    )

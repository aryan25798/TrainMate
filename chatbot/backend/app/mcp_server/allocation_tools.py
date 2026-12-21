"""Allocation MCP tools: run_allocation, explain_allocation, reallocate_cohort, override_trainer."""

from __future__ import annotations

from typing import Any

from psycopg import AsyncConnection

from app.allocation.scorer import calculate_breakdown, evaluate_trainer, rank_evaluations
from app.auth.models import CallerContext, Role
from app.db import cohort_repo, notification_repo, trainer_repo
from app.guardrail.policy import assert_cohort_read_access, assert_cohort_write_access
from app.mcp_server.schemas import (
    ExplainAllocationInput,
    OverrideTrainerInput,
    ReallocateCohortInput,
    RunAllocationInput,
    ToolErrorCode,
    ToolErrorModel,
    ToolExecutionResult,
)
from app.mcp_server.tx_helpers import (
    allocate_locked_cohort_in_tx,
    evaluation_to_dict,
    row_to_cohort_input,
    row_to_trainer_input,
    serialize_row,
)


async def tool_run_allocation(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: RunAllocationInput,
) -> ToolExecutionResult:
    locked = await cohort_repo.get_cohort_by_id(conn, args.cohort_id, for_update=True)
    if locked is None:
        return ToolExecutionResult(
            ok=False,
            tool_name="run_allocation",
            error=ToolErrorModel(code=ToolErrorCode.NOT_FOUND, message=f"Cohort #{args.cohort_id} not found"),
        )
    assert_cohort_write_access(caller, int(locked["coach_user_id"]))

    if locked.get("assigned_trainer_id") is not None:
        return ToolExecutionResult(
            ok=False,
            tool_name="run_allocation",
            error=ToolErrorModel(
                code=ToolErrorCode.CONFLICT,
                message="Cohort already has an assigned trainer. Use reallocate_cohort or override_trainer.",
            ),
        )

    allocated, winner_eval = await allocate_locked_cohort_in_tx(conn, locked, caller)
    serialized = serialize_row(allocated)
    cards: list[dict[str, Any]] = [{"type": "cohort", "cohort": serialized}]
    if winner_eval:
        cards.append(
            {"type": "score_breakdown", "cohort_code": allocated["cohort_code"], **evaluation_to_dict(winner_eval)}
        )
    return ToolExecutionResult(
        ok=True,
        tool_name="run_allocation",
        data={
            "cohort": serialized,
            "winner": evaluation_to_dict(winner_eval) if winner_eval else None,
        },
        cards=cards,
    )


async def tool_explain_allocation(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: ExplainAllocationInput,
) -> ToolExecutionResult:
    cohort = await cohort_repo.get_cohort_by_id(conn, args.cohort_id)
    if cohort is None:
        return ToolExecutionResult(
            ok=False,
            tool_name="explain_allocation",
            error=ToolErrorModel(code=ToolErrorCode.NOT_FOUND, message=f"Cohort #{args.cohort_id} not found"),
        )
    assert_cohort_read_access(
        caller,
        coach_user_id=int(cohort["coach_user_id"]),
        assigned_trainer_id=int(cohort["assigned_trainer_id"])
        if cohort.get("assigned_trainer_id") is not None
        else None,
    )

    cohort_input = row_to_cohort_input(cohort)
    assigned_tid = cohort.get("assigned_trainer_id")
    assigned_breakdown: dict[str, Any] | None = None
    if assigned_tid is not None:
        assigned_t = await trainer_repo.get_trainer_by_id(conn, int(assigned_tid))
        if assigned_t is not None:
            prev_cnt = await cohort_repo.count_completed_cohorts_before(
                conn, int(assigned_tid), cohort_input.start_date
            )
            from app.allocation.scorer import calculate_breakdown

            bd = calculate_breakdown(row_to_trainer_input(assigned_t), cohort_input, prev_cnt)
            assigned_breakdown = {
                "trainer_id": int(assigned_tid),
                "trainer_name": assigned_t["name"],
                "skill_score": bd.skill_score,
                "availability_score": bd.availability_score,
                "workload_score": bd.workload_score,
                "experience_score": bd.experience_score,
                "previous_cohorts_score": bd.previous_cohorts_score,
                "total_score": bd.total_score,
                "explanation": bd.explanation,
            }

    candidates_ranked: list[dict[str, Any]] = []
    if caller.role in {Role.ADMIN, Role.COACH}:
        all_trainers = await trainer_repo.list_all_trainers(conn)
        prev_map = await cohort_repo.count_completed_cohorts_for_trainers_before(
            conn, [int(t["trainer_id"]) for t in all_trainers], cohort_input.start_date
        )
        evals = [
            evaluate_trainer(row_to_trainer_input(t), cohort_input, prev_map.get(int(t["trainer_id"]), 0))
            for t in all_trainers
        ]
        candidates_ranked = [evaluation_to_dict(ev) for ev in rank_evaluations(evals)]

    cards: list[dict[str, Any]] = []
    if assigned_breakdown:
        cards.append(
            {
                "type": "score_breakdown",
                "cohort_id": cohort["cohort_id"],
                "cohort_code": cohort["cohort_code"],
                "trainer_id": assigned_breakdown["trainer_id"],
                "trainer_name": assigned_breakdown["trainer_name"],
                "breakdown": assigned_breakdown,
            }
        )

    return ToolExecutionResult(
        ok=True,
        tool_name="explain_allocation",
        data={
            "cohort": serialize_row(cohort),
            "persisted_score": cohort.get("allocation_score"),
            "persisted_explanation": cohort.get("allocation_explanation"),
            "allocation_type": cohort.get("allocation_type"),
            "assigned_breakdown": assigned_breakdown,
            "eligible_candidates": candidates_ranked,
        },
        cards=cards,
    )


async def tool_reallocate_cohort(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: ReallocateCohortInput,
) -> ToolExecutionResult:
    locked = await cohort_repo.get_cohort_by_id(conn, args.cohort_id, for_update=True)
    if locked is None:
        return ToolExecutionResult(
            ok=False,
            tool_name="reallocate_cohort",
            error=ToolErrorModel(code=ToolErrorCode.NOT_FOUND, message=f"Cohort #{args.cohort_id} not found"),
        )
    assert_cohort_write_access(caller, int(locked["coach_user_id"]))

    old_tid = locked.get("assigned_trainer_id")
    if old_tid is not None:
        locked_old = await trainer_repo.get_trainer_by_id(conn, int(old_tid), for_update=True)
        if locked_old is not None:
            await trainer_repo.adjust_trainer_workload(conn, int(old_tid), -1, caller.user_id)
        await cohort_repo.update_cohort_status_only(
            conn,
            args.cohort_id,
            int(locked["version"]),
            status="PENDING",
            updated_by=caller.user_id,
            clear_trainer=True,
            explanation="Reallocation requested",
        )
        locked = await cohort_repo.get_cohort_by_id(conn, args.cohort_id, for_update=True)
        assert locked is not None

    allocated, winner_eval = await allocate_locked_cohort_in_tx(conn, locked, caller)
    serialized = serialize_row(allocated)
    cards: list[dict[str, Any]] = [{"type": "cohort", "cohort": serialized}]
    if winner_eval:
        cards.append(
            {"type": "score_breakdown", "cohort_code": allocated["cohort_code"], **evaluation_to_dict(winner_eval)}
        )
    return ToolExecutionResult(
        ok=True,
        tool_name="reallocate_cohort",
        data={
            "cohort": serialized,
            "previous_trainer_id": old_tid,
            "winner": evaluation_to_dict(winner_eval) if winner_eval else None,
        },
        cards=cards,
    )


async def tool_override_trainer(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: OverrideTrainerInput,
) -> ToolExecutionResult:
    if caller.role != Role.ADMIN:
        return ToolExecutionResult(
            ok=False,
            tool_name="override_trainer",
            error=ToolErrorModel(code=ToolErrorCode.FORBIDDEN, message="Only ADMIN can override trainer allocation"),
        )

    reason = args.reason.strip()
    if not reason:
        return ToolExecutionResult(
            ok=False,
            tool_name="override_trainer",
            error=ToolErrorModel(
                code=ToolErrorCode.VALIDATION_ERROR, message="A written reason is required for override"
            ),
        )

    # 1. Lock cohort first
    cohort = await cohort_repo.get_cohort_by_id(conn, args.cohort_id, for_update=True)
    if cohort is None:
        return ToolExecutionResult(
            ok=False,
            tool_name="override_trainer",
            error=ToolErrorModel(code=ToolErrorCode.NOT_FOUND, message=f"Cohort #{args.cohort_id} not found"),
        )

    old_tid = int(cohort["assigned_trainer_id"]) if cohort.get("assigned_trainer_id") is not None else None
    if old_tid == args.new_trainer_id:
        serialized = serialize_row(cohort)
        return ToolExecutionResult(
            ok=True,
            tool_name="override_trainer",
            data={"cohort": serialized, "unchanged": True},
            cards=[{"type": "cohort", "cohort": serialized}],
        )

    # 2. Lock trainers in strict ascending ID order
    to_lock = [args.new_trainer_id] + ([old_tid] if old_tid is not None else [])
    locked_trainers = await trainer_repo.lock_trainers_ordered(conn, to_lock)
    new_trainer = locked_trainers.get(args.new_trainer_id)
    if new_trainer is None:
        return ToolExecutionResult(
            ok=False,
            tool_name="override_trainer",
            error=ToolErrorModel(code=ToolErrorCode.NOT_FOUND, message=f"Trainer #{args.new_trainer_id} not found"),
        )
    old_trainer = locked_trainers.get(old_tid) if old_tid is not None else None

    cohort_input = row_to_cohort_input(cohort)
    prev_cnt = await cohort_repo.count_completed_cohorts_before(conn, args.new_trainer_id, cohort_input.start_date)
    ev = evaluate_trainer(row_to_trainer_input(new_trainer), cohort_input, prev_cnt)
    bd = ev.breakdown or calculate_breakdown(row_to_trainer_input(new_trainer), cohort_input, prev_cnt)

    # Admin super-user override bypasses automatic eligibility gates, recording warnings instead
    warnings: list[str] = []
    if not ev.eligible:
        if bd.skill_score == 0:
            warnings.append("No required skill matches")
        if bd.availability_score == 0:
            warnings.append(
                f"Availability window ({new_trainer['available_from']} to {new_trainer['available_till']}) "
                f"does not cover cohort dates ({cohort['start_date']} to {cohort['end_date']})"
            )
        if int(new_trainer["current_workload"]) >= int(new_trainer["max_workload"]):
            warnings.append(
                f"Workload at capacity ({new_trainer['current_workload']} of {new_trainer['max_workload']})"
            )
        if not warnings and ev.ineligibility_reason:
            warnings.append(ev.ineligibility_reason)

    # 3. Adjust both trainers' workloads in the same transaction
    if old_trainer is not None and old_tid is not None:
        await trainer_repo.adjust_trainer_workload(conn, old_tid, -1, caller.user_id)
    await trainer_repo.adjust_trainer_workload(conn, args.new_trainer_id, +1, caller.user_id)

    # 4. Update cohort with ADMIN_OVERRIDE
    explanation = f"Manual Override: {reason}"
    if warnings:
        explanation = f"{explanation} | Warnings: {'; '.join(warnings)}"
    updated = await cohort_repo.update_cohort_allocation(
        conn,
        args.cohort_id,
        assigned_trainer_id=args.new_trainer_id,
        status="ASSIGNED",
        allocation_score=bd.total_score,
        allocation_explanation=explanation[:1000],
        allocation_type="ADMIN_OVERRIDE",
        updated_by=caller.user_id,
    )
    assert updated is not None

    # 5. Notify affected users
    code = str(cohort["cohort_code"])
    await notification_repo.create_notification(
        conn,
        cohort_id=args.cohort_id,
        receiver_user_id=int(new_trainer["user_id"]),
        notification_type="COHORT_ASSIGNMENT",
        message=f"You have been assigned to cohort {code} by Admin override.",
    )
    if old_trainer is not None:
        await notification_repo.create_notification(
            conn,
            cohort_id=args.cohort_id,
            receiver_user_id=int(old_trainer["user_id"]),
            notification_type="TRAINER_REPLACED",
            message=f"You have been unassigned from cohort {code}.",
        )
    if cohort.get("coach_user_id") is not None:
        await notification_repo.create_notification(
            conn,
            cohort_id=args.cohort_id,
            receiver_user_id=int(cohort["coach_user_id"]),
            notification_type="TRAINER_REASSIGNED",
            message=f"Trainer for cohort {code} was changed to {new_trainer['name']}. Reason: {reason}",
        )

    refreshed = await cohort_repo.get_cohort_by_id(conn, args.cohort_id)
    serialized = serialize_row(refreshed or updated)
    return ToolExecutionResult(
        ok=True,
        tool_name="override_trainer",
        data={"cohort": serialized, "evaluation": evaluation_to_dict(ev), "warnings": warnings},
        cards=[
            {"type": "cohort", "cohort": serialized},
            {"type": "score_breakdown", "cohort_code": code, **evaluation_to_dict(ev)},
        ],
    )

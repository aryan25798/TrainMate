"""Trainer MCP tools: search_trainers, get_trainer_capacity, check_trainer_eligibility, set_trainer_availability."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from psycopg import AsyncConnection

from app.allocation.scorer import evaluate_trainer
from app.auth.models import CallerContext, Role
from app.db import cohort_repo, trainer_repo
from app.guardrail.policy import assert_cohort_read_access, assert_trainer_read_access
from app.mcp_server.schemas import (
    CheckTrainerEligibilityInput,
    GetTrainerCapacityInput,
    SearchTrainersInput,
    SetTrainerAvailabilityInput,
    ToolErrorCode,
    ToolErrorModel,
    ToolExecutionResult,
)
from app.mcp_server.tx_helpers import evaluation_to_dict, row_to_cohort_input, row_to_trainer_input, serialize_row


async def tool_search_trainers(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: SearchTrainersInput,
) -> ToolExecutionResult:
    rows = await trainer_repo.search_trainers_scoped(
        conn,
        caller,
        query=args.query,
        skill=args.skill,
        only_available=args.only_available,
        limit=args.limit,
        offset=args.offset,
    )
    items = [serialize_row(r) for r in rows]
    cards = [{"type": "trainer_list", "trainers": items}] if items else []
    return ToolExecutionResult(
        ok=True,
        tool_name="search_trainers",
        data={"count": len(items), "trainers": items},
        cards=cards,
    )


async def tool_get_trainer_capacity(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: GetTrainerCapacityInput,
) -> ToolExecutionResult:
    target_id = args.trainer_id
    if caller.role == Role.TRAINER:
        if caller.trainer_id is None:
            return ToolExecutionResult(
                ok=False,
                tool_name="get_trainer_capacity",
                error=ToolErrorModel(code=ToolErrorCode.FORBIDDEN, message="Trainer profile missing"),
            )
        if target_id is not None and target_id != caller.trainer_id:
            return ToolExecutionResult(
                ok=False,
                tool_name="get_trainer_capacity",
                error=ToolErrorModel(code=ToolErrorCode.FORBIDDEN, message="Trainers may only view their own capacity"),
            )
        target_id = caller.trainer_id

    if target_id is None:
        rows = await trainer_repo.search_trainers_scoped(conn, caller, limit=50, offset=0)
        items = [
            {
                **serialize_row(r),
                "workload_ratio": f"{r['current_workload']}/{r['max_workload']}",
            }
            for r in rows
        ]
        return ToolExecutionResult(
            ok=True,
            tool_name="get_trainer_capacity",
            data={"count": len(items), "trainers": items},
            cards=[{"type": "trainer_list", "trainers": items}] if items else [],
        )

    if caller.role == Role.COACH:
        relevant = await trainer_repo.coach_relevant_trainer_ids(conn, caller.user_id)
        assert_trainer_read_access(caller, target_id, relevant)

    row = await trainer_repo.get_trainer_by_id(conn, target_id)
    if row is None:
        return ToolExecutionResult(
            ok=False,
            tool_name="get_trainer_capacity",
            error=ToolErrorModel(code=ToolErrorCode.NOT_FOUND, message=f"Trainer #{target_id} not found"),
        )
    serialized = serialize_row(row)
    serialized["workload_ratio"] = f"{row['current_workload']}/{row['max_workload']}"
    return ToolExecutionResult(
        ok=True,
        tool_name="get_trainer_capacity",
        data={"trainer": serialized},
        cards=[{"type": "trainer", "trainer": serialized}],
    )


async def tool_check_trainer_eligibility(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: CheckTrainerEligibilityInput,
) -> ToolExecutionResult:
    if caller.role not in {Role.ADMIN, Role.COACH}:
        return ToolExecutionResult(
            ok=False,
            tool_name="check_trainer_eligibility",
            error=ToolErrorModel(code=ToolErrorCode.FORBIDDEN, message="Role cannot check trainer eligibility"),
        )

    cohort = await cohort_repo.get_cohort_by_id(conn, args.cohort_id)
    if cohort is None:
        return ToolExecutionResult(
            ok=False,
            tool_name="check_trainer_eligibility",
            error=ToolErrorModel(code=ToolErrorCode.NOT_FOUND, message=f"Cohort #{args.cohort_id} not found"),
        )
    assert_cohort_read_access(caller, coach_user_id=int(cohort["coach_user_id"]), assigned_trainer_id=None)

    trainer = await trainer_repo.get_trainer_by_id(conn, args.trainer_id)
    if trainer is None:
        return ToolExecutionResult(
            ok=False,
            tool_name="check_trainer_eligibility",
            error=ToolErrorModel(code=ToolErrorCode.NOT_FOUND, message=f"Trainer #{args.trainer_id} not found"),
        )

    cohort_input = row_to_cohort_input(cohort)
    prev_cnt = await cohort_repo.count_completed_cohorts_before(conn, args.trainer_id, cohort_input.start_date)
    ev = evaluate_trainer(row_to_trainer_input(trainer), cohort_input, prev_cnt)
    ev_dict = evaluation_to_dict(ev)
    return ToolExecutionResult(
        ok=True,
        tool_name="check_trainer_eligibility",
        data={"cohort_id": args.cohort_id, "cohort_code": cohort["cohort_code"], "evaluation": ev_dict},
        cards=[{"type": "score_breakdown", "cohort_code": cohort["cohort_code"], **ev_dict}] if ev.eligible else [],
    )


async def tool_set_trainer_availability(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: SetTrainerAvailabilityInput,
) -> ToolExecutionResult:
    if caller.role != Role.ADMIN:
        return ToolExecutionResult(
            ok=False,
            tool_name="set_trainer_availability",
            error=ToolErrorModel(code=ToolErrorCode.FORBIDDEN, message="Only ADMIN can update trainer availability"),
        )

    locked = await trainer_repo.get_trainer_by_id(conn, args.trainer_id, for_update=True)
    if locked is None:
        return ToolExecutionResult(
            ok=False,
            tool_name="set_trainer_availability",
            error=ToolErrorModel(code=ToolErrorCode.NOT_FOUND, message=f"Trainer #{args.trainer_id} not found"),
        )

    today = date.today()
    if args.available:
        av_from = args.available_from or today
        av_till = args.available_till or (today + timedelta(days=180))
    else:
        av_from = args.available_from or locked["available_from"]
        av_till = args.available_till or (today - timedelta(days=1))

    if av_till < av_from and args.available:
        return ToolExecutionResult(
            ok=False,
            tool_name="set_trainer_availability",
            error=ToolErrorModel(
                code=ToolErrorCode.VALIDATION_ERROR,
                message="available_till cannot be before available_from",
            ),
        )

    await trainer_repo.update_trainer_availability(
        conn,
        args.trainer_id,
        available_from=av_from,
        available_till=av_till,
        updated_by=caller.user_id,
    )
    refreshed = await trainer_repo.get_trainer_by_id(conn, args.trainer_id)
    serialized = serialize_row(refreshed or locked)
    return ToolExecutionResult(
        ok=True,
        tool_name="set_trainer_availability",
        data={"trainer": serialized},
        cards=[{"type": "trainer", "trainer": serialized}],
    )

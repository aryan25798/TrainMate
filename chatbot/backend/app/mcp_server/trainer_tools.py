"""Trainer MCP tools: search_trainers, get_trainer_capacity, check_trainer_eligibility, set_trainer_availability."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from psycopg import AsyncConnection
from psycopg import errors as pg_errors

from app.allocation.scorer import evaluate_trainer
from app.auth.models import CallerContext, Role
from app.auth.passwords import hash_password
from app.db import cohort_repo, snapshot_repo, trainer_repo, user_repo
from app.db.transactions import savepoint
from app.guardrail.policy import assert_cohort_read_access, assert_trainer_read_access
from app.mcp_server.schemas import (
    CheckTrainerEligibilityInput,
    CreateTrainerInput,
    DeleteTrainerInput,
    GetTrainerCapacityInput,
    ListTrainersInput,
    RestoreTrainerInput,
    SearchTrainersInput,
    SetTrainerAvailabilityInput,
    ToolErrorCode,
    ToolErrorModel,
    ToolExecutionResult,
    UpdateTrainersInput,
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
    total_count = await trainer_repo.count_trainers_filtered(
        conn,
        caller,
        query=args.query,
        skill=args.skill,
        only_available=args.only_available,
    )
    items = [serialize_row(r) for r in rows]
    next_cursor = str(items[-1]["trainer_id"]) if items and (args.offset + len(items)) < total_count else None
    dq = await snapshot_repo.compute_trainer_data_quality(conn) if caller.role == Role.ADMIN else {}
    filter_parts = [p for p in (args.query, args.skill, "available only" if args.only_available else None) if p]
    filter_summary = f"trainers matching {', '.join(filter_parts)}" if filter_parts else "active trainers"
    cards = [
        {
            "type": "result_table",
            "entity": "trainer",
            "total_count": total_count,
            "returned_count": len(items),
            "next_cursor": next_cursor,
            "filter_summary": filter_summary,
            "definition_used": "active_trainers: deleted_at IS NULL, ordered by trainer_id ASC",
            "rows": items[:25],
        }
    ]
    return ToolExecutionResult(
        ok=True,
        tool_name="search_trainers",
        data={
            "count": len(items),
            "returned_count": len(items),
            "total_count": total_count,
            "next_cursor": next_cursor,
            "definition_used": "active_trainers: deleted_at IS NULL, ordered by trainer_id ASC",
            "data_quality": dq,
            "trainers": items,
        },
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
            cards=(
                [
                    {
                        "type": "result_table",
                        "entity": "trainer",
                        "total_count": len(items),
                        "returned_count": len(items[:25]),
                        "next_cursor": None,
                        "filter_summary": "Trainer capacity overview",
                        "definition_used": "active_trainers: deleted_at IS NULL, ordered by trainer_id ASC",
                        "rows": items[:25],
                    }
                ]
                if items
                else []
            ),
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


async def tool_list_trainers(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: ListTrainersInput,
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
    total_count = await trainer_repo.count_trainers_filtered(
        conn,
        caller,
        query=args.query,
        skill=args.skill,
        only_available=args.only_available,
    )
    items = [serialize_row(r) for r in rows]
    next_cursor = str(items[-1]["trainer_id"]) if items and (args.offset + len(items)) < total_count else None
    dq = await snapshot_repo.compute_trainer_data_quality(conn) if caller.role == Role.ADMIN else {}
    filter_parts = [p for p in (args.query, args.skill, "available only" if args.only_available else None) if p]
    filter_summary = f"trainers matching {', '.join(filter_parts)}" if filter_parts else "active trainers"
    return ToolExecutionResult(
        ok=True,
        tool_name="list_trainers",
        data={
            "count": len(items),
            "returned_count": len(items),
            "total_count": total_count,
            "next_cursor": next_cursor,
            "definition_used": "active_trainers: deleted_at IS NULL, ordered by trainer_id ASC",
            "data_quality": dq,
            "trainers": items,
        },
        cards=[
            {
                "type": "result_table",
                "entity": "trainer",
                "total_count": total_count,
                "returned_count": len(items),
                "next_cursor": next_cursor,
                "filter_summary": filter_summary,
                "definition_used": "active_trainers: deleted_at IS NULL, ordered by trainer_id ASC",
                "rows": items[:25],
            }
        ],
    )


async def tool_create_trainer(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: CreateTrainerInput,
) -> ToolExecutionResult:
    if caller.role != Role.ADMIN:
        return ToolExecutionResult(
            ok=False,
            tool_name="create_trainer",
            error=ToolErrorModel(code=ToolErrorCode.FORBIDDEN, message="Only ADMIN can create trainers"),
        )
    pw_hash = hash_password(args.password)
    try:
        async with savepoint(conn):
            user_row = await user_repo.create_user_row(
                conn,
                name=args.name,
                email=args.email,
                password_hash=pw_hash,
                role=Role.TRAINER.value,
                updated_by=caller.user_id,
            )
    except pg_errors.UniqueViolation:
        return ToolExecutionResult(
            ok=False,
            tool_name="create_trainer",
            error=ToolErrorModel(code=ToolErrorCode.CONFLICT, message=f"Email '{args.email}' already exists"),
        )

    created = await trainer_repo.create_trainer_row(
        conn,
        user_id=int(user_row["user_id"]),
        skill_set=args.skill_set,
        experience_years=args.experience_years,
        available_from=args.available_from,
        available_till=args.available_till,
        max_workload=args.max_workload,
        updated_by=caller.user_id,
    )
    full = await trainer_repo.get_trainer_by_id(conn, int(created["trainer_id"]))
    serialized = serialize_row(full or created)
    return ToolExecutionResult(
        ok=True,
        tool_name="create_trainer",
        data={"trainer": serialized},
        cards=[{"type": "trainer", "trainer": serialized}],
    )


async def tool_update_trainers(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: UpdateTrainersInput,
) -> ToolExecutionResult:
    if caller.role != Role.ADMIN:
        return ToolExecutionResult(
            ok=False,
            tool_name="update_trainers",
            error=ToolErrorModel(code=ToolErrorCode.FORBIDDEN, message="Only ADMIN can bulk update trainers"),
        )

    trainer_ids = [u.trainer_id for u in args.updates]
    locked_map = await trainer_repo.lock_trainers_ordered(conn, trainer_ids)
    missing = [tid for tid in trainer_ids if tid not in locked_map]
    if missing:
        return ToolExecutionResult(
            ok=False,
            tool_name="update_trainers",
            error=ToolErrorModel(code=ToolErrorCode.NOT_FOUND, message=f"Trainer(s) not found: {missing}"),
        )

    updated_rows: list[dict[str, Any]] = []
    for entry in args.updates:
        cur = locked_map[entry.trainer_id]
        eff_from = entry.available_from or cur["available_from"]
        eff_till = entry.available_till or cur["available_till"]
        if eff_till < eff_from:
            return ToolExecutionResult(
                ok=False,
                tool_name="update_trainers",
                error=ToolErrorModel(
                    code=ToolErrorCode.VALIDATION_ERROR,
                    message=(
                        f"Trainer #{entry.trainer_id} ({cur['name']}): available_till cannot be before available_from"
                    ),
                ),
            )
        if entry.name is not None or entry.email is not None:
            try:
                async with savepoint(conn):
                    await user_repo.update_user_fields(
                        conn,
                        int(cur["user_id"]),
                        name=entry.name,
                        email=entry.email,
                        updated_by=caller.user_id,
                    )
            except pg_errors.UniqueViolation:
                return ToolExecutionResult(
                    ok=False,
                    tool_name="update_trainers",
                    error=ToolErrorModel(code=ToolErrorCode.CONFLICT, message=f"Email '{entry.email}' already exists"),
                )
        await trainer_repo.update_trainer_fields(
            conn,
            entry.trainer_id,
            skill_set=entry.skill_set,
            experience_years=entry.experience_years,
            available_from=entry.available_from,
            available_till=entry.available_till,
            max_workload=entry.max_workload,
            updated_by=caller.user_id,
        )
        # Re-read post-commit/post-update truth inside the transaction
        refreshed = await trainer_repo.get_trainer_by_id(conn, entry.trainer_id)
        if refreshed is not None:
            updated_rows.append(serialize_row(refreshed))

    return ToolExecutionResult(
        ok=True,
        tool_name="update_trainers",
        data={"count": len(updated_rows), "trainers": updated_rows},
        cards=[{"type": "trainer_list", "trainers": updated_rows}] if updated_rows else [],
    )


async def tool_delete_trainer(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: DeleteTrainerInput,
) -> ToolExecutionResult:
    if caller.role != Role.ADMIN:
        return ToolExecutionResult(
            ok=False,
            tool_name="delete_trainer",
            error=ToolErrorModel(code=ToolErrorCode.FORBIDDEN, message="Only ADMIN can delete trainers"),
        )
    locked = await trainer_repo.get_trainer_by_id(conn, args.trainer_id, for_update=True)
    if locked is None:
        return ToolExecutionResult(
            ok=False,
            tool_name="delete_trainer",
            error=ToolErrorModel(code=ToolErrorCode.NOT_FOUND, message=f"Trainer #{args.trainer_id} not found"),
        )
    open_cnt = await trainer_repo.count_trainer_open_cohorts(conn, args.trainer_id)
    if open_cnt > 0:
        return ToolExecutionResult(
            ok=False,
            tool_name="delete_trainer",
            error=ToolErrorModel(
                code=ToolErrorCode.CONFLICT,
                message=(
                    f"Cannot soft-delete trainer {locked['name']} (#{args.trainer_id}): "
                    f"assigned to {open_cnt} open cohort(s). Reassign or close them first."
                ),
            ),
        )
    soft_deleted = await trainer_repo.soft_delete_trainer_row(conn, args.trainer_id, updated_by=caller.user_id)
    user_soft_deleted = False
    if soft_deleted is not None and args.include_linked_user and locked.get("user_id") is not None:
        user_soft_deleted = await user_repo.delete_user_row(conn, int(locked["user_id"]))
    return ToolExecutionResult(
        ok=soft_deleted is not None,
        tool_name="delete_trainer",
        data={
            "deleted": soft_deleted is not None,
            "soft_deleted": soft_deleted is not None,
            "trainer_id": args.trainer_id,
            "trainer_name": locked["name"],
            "linked_user_deactivated": user_soft_deleted,
            "deleted_at": soft_deleted["deleted_at"].isoformat()
            if soft_deleted and soft_deleted.get("deleted_at")
            else None,
        },
    )


async def tool_restore_trainer(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: RestoreTrainerInput,
) -> ToolExecutionResult:
    if caller.role != Role.ADMIN:
        return ToolExecutionResult(
            ok=False,
            tool_name="restore_trainer",
            error=ToolErrorModel(
                code=ToolErrorCode.FORBIDDEN,
                message="Role does not hold permission 'trainer:restore'.",
            ),
        )
    restored = await trainer_repo.restore_trainer_row(conn, args.trainer_id, updated_by=caller.user_id)
    if restored is None:
        return ToolExecutionResult(
            ok=False,
            tool_name="restore_trainer",
            error=ToolErrorModel(
                code=ToolErrorCode.NOT_FOUND,
                message=f"Soft-deleted trainer #{args.trainer_id} not found.",
            ),
        )
    return ToolExecutionResult(
        ok=True,
        tool_name="restore_trainer",
        data={"restored": True, "trainer_id": args.trainer_id, "trainer": serialize_row(restored)},
    )

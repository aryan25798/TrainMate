"""Shared transactional allocation, mapping, and notification helpers."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from psycopg import AsyncConnection

from app.allocation.models import CohortInput, TrainerEvaluation, TrainerInput
from app.allocation.scorer import evaluate_trainer, rank_evaluations
from app.auth.models import CallerContext
from app.db import cohort_repo, notification_repo, trainer_repo, user_repo


def _to_date(val: Any) -> date:
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    return date.fromisoformat(str(val))


def row_to_trainer_input(row: dict[str, Any]) -> TrainerInput:
    return TrainerInput(
        trainer_id=int(row["trainer_id"]),
        user_id=int(row["user_id"]),
        name=str(row.get("name") or f"Trainer #{row['trainer_id']}"),
        skill_set=str(row["skill_set"]),
        experience_years=float(row["experience_years"]) if row["experience_years"] is not None else None,
        available_from=_to_date(row["available_from"]) if row["available_from"] is not None else None,
        available_till=_to_date(row["available_till"]) if row["available_till"] is not None else None,
        current_workload=int(row["current_workload"]),
        max_workload=int(row["max_workload"]),
    )


def row_to_cohort_input(row: dict[str, Any]) -> CohortInput:
    return CohortInput(
        cohort_id=int(row["cohort_id"]),
        cohort_code=str(row["cohort_code"]),
        required_skill=str(row["required_skill"]),
        start_date=_to_date(row["start_date"]),
        end_date=_to_date(row["end_date"]),
        location=str(row.get("location") or ""),
        trainee_count=int(row.get("trainee_count") or 0),
    )


def serialize_row(row: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in row.items():
        if isinstance(v, datetime | date):
            out[k] = v.isoformat()
        else:
            out[k] = v
    return out


def evaluation_to_dict(ev: TrainerEvaluation) -> dict[str, Any]:
    data: dict[str, Any] = {
        "trainer_id": ev.trainer.trainer_id,
        "trainer_name": ev.trainer.name,
        "eligible": ev.eligible,
        "ineligibility_reason": ev.ineligibility_reason,
        "total_score": ev.total_score,
        "current_workload": ev.trainer.current_workload,
        "max_workload": ev.trainer.max_workload,
        "experience_years": ev.trainer.experience_years,
    }
    if ev.breakdown is not None:
        data["breakdown"] = {
            "skill_score": ev.breakdown.skill_score,
            "availability_score": ev.breakdown.availability_score,
            "workload_score": ev.breakdown.workload_score,
            "experience_score": ev.breakdown.experience_score,
            "previous_cohorts_score": ev.breakdown.previous_cohorts_score,
            "total_score": ev.breakdown.total_score,
            "matched_skills_count": ev.breakdown.matched_skills_count,
            "total_required_skills": ev.breakdown.total_required_skills,
            "previous_cohorts_count": ev.breakdown.previous_cohorts_count,
            "explanation": ev.breakdown.explanation,
        }
    return data


async def allocate_locked_cohort_in_tx(
    conn: AsyncConnection[dict[str, Any]],
    locked_cohort: dict[str, Any],
    caller: CallerContext,
) -> tuple[dict[str, Any], TrainerEvaluation | None]:
    """Run deterministic TrainMate allocation inside an open transaction where locked_cohort is FOR UPDATE."""
    cohort_id = int(locked_cohort["cohort_id"])
    cohort_input = row_to_cohort_input(locked_cohort)
    all_trainers = await trainer_repo.list_all_trainers(conn)
    trainer_ids = [int(t["trainer_id"]) for t in all_trainers]
    prev_counts = await cohort_repo.count_completed_cohorts_for_trainers_before(
        conn, trainer_ids, cohort_input.start_date
    )

    evals = [
        evaluate_trainer(
            row_to_trainer_input(t),
            cohort_input,
            prev_counts.get(int(t["trainer_id"]), 0),
        )
        for t in all_trainers
    ]
    ranked = rank_evaluations(evals)

    winner_eval: TrainerEvaluation | None = None
    locked_winner_row: dict[str, Any] | None = None

    for candidate in ranked:
        locked_t = await trainer_repo.get_trainer_by_id(conn, candidate.trainer.trainer_id, for_update=True)
        if locked_t is None:
            continue
        prev_cnt = await cohort_repo.count_completed_cohorts_before(
            conn, candidate.trainer.trainer_id, cohort_input.start_date
        )
        recheck = evaluate_trainer(row_to_trainer_input(locked_t), cohort_input, prev_cnt)
        if recheck.eligible:
            winner_eval = recheck
            locked_winner_row = locked_t
            break

    if winner_eval is None or locked_winner_row is None:
        explanation = (
            "No eligible trainer available matching skills and dates"
            if not ranked
            else "No eligible trainer available after re-check"
        )
        updated = await cohort_repo.update_cohort_allocation(
            conn,
            cohort_id,
            assigned_trainer_id=None,
            status="UNASSIGNED",
            allocation_score=None,
            allocation_explanation=explanation,
            allocation_type="AUTOMATIC",
            updated_by=caller.user_id,
        )
        assert updated is not None
        if locked_cohort.get("coach_user_id") is not None:
            await notification_repo.create_notification(
                conn,
                cohort_id=cohort_id,
                receiver_user_id=int(locked_cohort["coach_user_id"]),
                notification_type="ALLOCATION_PENDING",
                message=(
                    f"No eligible trainer was found for cohort {cohort_input.cohort_code}. "
                    "Status set to UNASSIGNED."
                ),
            )
        for admin_id in await user_repo.list_admin_user_ids(conn):
            await notification_repo.create_notification(
                conn,
                cohort_id=cohort_id,
                receiver_user_id=admin_id,
                notification_type="UNASSIGNED_ALERT",
                message=f"Cohort {cohort_input.cohort_code} requires manual trainer assignment.",
            )
        refreshed = await cohort_repo.get_cohort_by_id(conn, cohort_id)
        return refreshed or updated, None

    winner_trainer_id = int(locked_winner_row["trainer_id"])
    winner_user_id = int(locked_winner_row["user_id"])
    winner_name = str(locked_winner_row["name"])
    assert winner_eval.breakdown is not None

    updated = await cohort_repo.update_cohort_allocation(
        conn,
        cohort_id,
        assigned_trainer_id=winner_trainer_id,
        status="ASSIGNED",
        allocation_score=winner_eval.total_score,
        allocation_explanation=winner_eval.breakdown.explanation,
        allocation_type="AUTOMATIC",
        updated_by=caller.user_id,
    )
    assert updated is not None

    await trainer_repo.adjust_trainer_workload(conn, winner_trainer_id, +1, caller.user_id)

    await notification_repo.create_notification(
        conn,
        cohort_id=cohort_id,
        receiver_user_id=winner_user_id,
        notification_type="COHORT_ASSIGNMENT",
        message=f"You have been assigned to lead cohort {cohort_input.cohort_code} ({cohort_input.required_skill}).",
    )
    if locked_cohort.get("coach_user_id") is not None:
        await notification_repo.create_notification(
            conn,
            cohort_id=cohort_id,
            receiver_user_id=int(locked_cohort["coach_user_id"]),
            notification_type="TRAINER_ASSIGNED",
            message=f"{winner_name} has been assigned to your cohort {cohort_input.cohort_code}.",
        )

    refreshed = await cohort_repo.get_cohort_by_id(conn, cohort_id)
    return refreshed or updated, winner_eval

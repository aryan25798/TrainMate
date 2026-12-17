"""Exact Python parity implementation of TrainMate's AllocationScorer."""

from __future__ import annotations

import hashlib
import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from app.allocation.models import CohortInput, ScoreBreakdown, TrainerEvaluation, TrainerInput

SKILL_WEIGHT = Decimal("40.0")
AVAILABILITY_WEIGHT = Decimal("20.0")
WORKLOAD_WEIGHT = Decimal("15.0")
EXPERIENCE_WEIGHT = Decimal("15.0")
PREVIOUS_COHORT_WEIGHT = Decimal("10.0")
TWO_PLACES = Decimal("0.01")
_SKILL_SPLIT_RE = re.compile(r"[,;/]")


def _round2(val: Decimal) -> float:
    return float(val.quantize(TWO_PLACES, rounding=ROUND_HALF_UP))


def parse_skills(skills_str: str | None) -> list[str]:
    """Split skills on comma, semicolon and slash; trim; drop empty entries."""
    if not skills_str or not skills_str.strip():
        return []
    return [part.strip() for part in _SKILL_SPLIT_RE.split(skills_str) if part.strip()]


def calculate_experience_score(experience_years: int) -> Decimal:
    """Whole years (truncated): <=2 -> 5, 3..5 -> 10, >5 -> 15."""
    if experience_years <= 2:
        return Decimal("5.0")
    if experience_years <= 5:
        return Decimal("10.0")
    return Decimal("15.0")


def calculate_previous_cohorts_score(completed_cohorts_count: int) -> Decimal:
    """Prior cohorts ending before this cohort start_date: 0->3, 1..2->5, 3..5->8, >5->10."""
    if completed_cohorts_count <= 0:
        return Decimal("3.0")
    if completed_cohorts_count <= 2:
        return Decimal("5.0")
    if completed_cohorts_count <= 5:
        return Decimal("8.0")
    return Decimal("10.0")


def calculate_breakdown(
    trainer: TrainerInput,
    cohort: CohortInput,
    previous_cohorts_count: int = 0,
) -> ScoreBreakdown:
    """Compute the 100-point allocation score breakdown."""
    required_skills = parse_skills(cohort.required_skill)
    trainer_skills = {s.lower() for s in parse_skills(trainer.skill_set)}
    matched_count = sum(1 for req in required_skills if req.lower() in trainer_skills)

    # A. Skill Match (0 to 40)
    if not required_skills:
        skill_dec = Decimal("0.0")
    else:
        raw_skill = (Decimal(matched_count) / Decimal(len(required_skills))) * SKILL_WEIGHT
        skill_dec = raw_skill.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)

    # B. Availability (0 or 20)
    available = (
        trainer.available_from is not None
        and trainer.available_till is not None
        and trainer.available_from <= cohort.start_date
        and trainer.available_till >= cohort.end_date
    )
    avail_dec = AVAILABILITY_WEIGHT if available else Decimal("0.0")

    # C. Current Workload (0 to 15)
    if trainer.max_workload <= 0:
        workload_dec = Decimal("0.0")
    else:
        headroom = max(0, trainer.max_workload - trainer.current_workload)
        raw_workload = (Decimal(headroom) / Decimal(trainer.max_workload)) * WORKLOAD_WEIGHT
        workload_dec = raw_workload.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)

    # D. Experience (5, 10, or 15; truncated whole years, null is 0)
    whole_years = int(trainer.experience_years) if trainer.experience_years is not None else 0
    exp_dec = calculate_experience_score(whole_years)

    # E. Cohort Delivery Track Record (3, 5, 8, or 10)
    prev_dec = calculate_previous_cohorts_score(previous_cohorts_count)

    total_dec = (skill_dec + avail_dec + workload_dec + exp_dec + prev_dec).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)

    skill_score = float(skill_dec)
    avail_score = float(avail_dec)
    workload_score = float(workload_dec)
    exp_score = float(exp_dec)
    prev_score = float(prev_dec)
    total_score = float(total_dec)

    explanation = (
        f"Skill Match: {skill_score:.1f}/40 ({matched_count}/{len(required_skills)} matched), "
        f"Availability: {avail_score:.1f}/20, "
        f"Workload: {workload_score:.1f}/15 ({trainer.current_workload}/{trainer.max_workload}), "
        f"Experience: {exp_score:.1f}/15, "
        f"Previous Cohorts: {prev_score:.1f}/10 ({previous_cohorts_count} completed). "
        f"Total: {total_score:.1f}/100"
    )

    return ScoreBreakdown(
        skill_score=skill_score,
        availability_score=avail_score,
        workload_score=workload_score,
        experience_score=exp_score,
        previous_cohorts_score=prev_score,
        total_score=total_score,
        matched_skills_count=matched_count,
        total_required_skills=len(required_skills),
        previous_cohorts_count=previous_cohorts_count,
        explanation=explanation,
    )


def evaluate_trainer(
    trainer: TrainerInput,
    cohort: CohortInput,
    previous_cohorts_count: int = 0,
) -> TrainerEvaluation:
    """Evaluate eligibility and compute 100-point score in exact TrainMate order."""
    # 1. Workload check
    if trainer.current_workload >= trainer.max_workload:
        return TrainerEvaluation(
            trainer=trainer,
            eligible=False,
            ineligibility_reason=(
                f"Trainer has reached maximum workload ({trainer.current_workload}/{trainer.max_workload})"
            ),
            total_score=0.0,
            breakdown=None,
        )

    # 2. Availability window check
    if trainer.available_from is None or trainer.available_till is None:
        return TrainerEvaluation(
            trainer=trainer,
            eligible=False,
            ineligibility_reason="Trainer availability dates are not set",
            total_score=0.0,
            breakdown=None,
        )

    if trainer.available_from > cohort.start_date or trainer.available_till < cohort.end_date:
        return TrainerEvaluation(
            trainer=trainer,
            eligible=False,
            ineligibility_reason=(
                f"Trainer availability does not cover cohort dates "
                f"({cohort.start_date.isoformat()} to {cohort.end_date.isoformat()})"
            ),
            total_score=0.0,
            breakdown=None,
        )

    # 3. Skill match check (at least 1 exact case-insensitive match)
    required_skills = parse_skills(cohort.required_skill)
    trainer_skills = {s.lower() for s in parse_skills(trainer.skill_set)}
    matched = sum(1 for req in required_skills if req.lower() in trainer_skills)
    if matched == 0:
        return TrainerEvaluation(
            trainer=trainer,
            eligible=False,
            ineligibility_reason=f"Trainer does not match required skills: {cohort.required_skill}",
            total_score=0.0,
            breakdown=None,
        )

    breakdown = calculate_breakdown(
        trainer=trainer,
        cohort=cohort,
        previous_cohorts_count=previous_cohorts_count,
    )
    return TrainerEvaluation(
        trainer=trainer,
        eligible=True,
        ineligibility_reason=None,
        total_score=breakdown.total_score,
        breakdown=breakdown,
    )


def rank_evaluations(evaluations: list[TrainerEvaluation]) -> list[TrainerEvaluation]:
    """Rank eligible evaluations deterministically:
    1. total_score descending
    2. current_workload ascending
    3. experience_years descending
    4. trainer_id ascending
    """
    eligible = [ev for ev in evaluations if ev.eligible]
    return sorted(
        eligible,
        key=lambda ev: (
            -ev.total_score,
            ev.trainer.current_workload,
            -(ev.trainer.experience_years or 0.0),
            ev.trainer.trainer_id,
        ),
    )


def compute_cohort_fingerprint(
    cohort_code: str,
    required_skill: str,
    start_date: date,
    end_date: date,
    location: str,
    trainee_count: int,
) -> str:
    """Compute SHA-256 fingerprint of normalized cohort attributes."""
    norm_skills = ",".join(sorted(s.lower() for s in parse_skills(required_skill)))
    canonical = "|".join(
        [
            cohort_code.strip().lower(),
            norm_skills,
            start_date.isoformat(),
            end_date.isoformat(),
            location.strip().lower(),
            str(int(trainee_count)),
        ]
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

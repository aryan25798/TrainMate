"""Pure data structures for deterministic TrainMate allocation scoring."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True, slots=True)
class TrainerInput:
    trainer_id: int
    user_id: int
    name: str
    skill_set: str
    experience_years: float | None
    available_from: date | None
    available_till: date | None
    current_workload: int
    max_workload: int


@dataclass(frozen=True, slots=True)
class CohortInput:
    cohort_id: int | None
    cohort_code: str
    required_skill: str
    start_date: date
    end_date: date
    location: str = ""
    trainee_count: int = 0


@dataclass(frozen=True, slots=True)
class ScoreBreakdown:
    skill_score: float
    availability_score: float
    workload_score: float
    experience_score: float
    previous_cohorts_score: float
    total_score: float
    matched_skills_count: int
    total_required_skills: int
    previous_cohorts_count: int
    explanation: str


@dataclass(frozen=True, slots=True)
class TrainerEvaluation:
    trainer: TrainerInput
    eligible: bool
    ineligibility_reason: str | None
    total_score: float
    breakdown: ScoreBreakdown | None

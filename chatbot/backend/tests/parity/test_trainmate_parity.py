"""Parity tests matching TrainMate's AllocationScorer.java and seed fixtures."""

from __future__ import annotations

from datetime import date

import pytest
from app.allocation.models import CohortInput, TrainerInput
from app.allocation.scorer import evaluate_trainer, rank_evaluations


@pytest.mark.parity
def test_parity_allocation_scorer_java_full_skill_match(sample_cohort: CohortInput) -> None:
    """Matches AllocationScorerTest.testFullSkillMatchScore()."""
    trainer = TrainerInput(
        trainer_id=1,
        user_id=3,
        name="Rahul Kumar",
        skill_set="Java, Spring Boot",
        experience_years=5.0,
        available_from=date(2026, 8, 1),
        available_till=date(2026, 12, 31),
        current_workload=1,
        max_workload=5,
    )
    ev = evaluate_trainer(trainer, sample_cohort, previous_cohorts_count=0)
    assert ev.eligible
    assert ev.breakdown is not None
    assert ev.breakdown.skill_score == 40.0
    assert ev.breakdown.availability_score == 20.0
    assert ev.breakdown.workload_score == 12.0
    assert ev.breakdown.experience_score == 10.0
    assert ev.breakdown.previous_cohorts_score == 3.0
    assert ev.total_score == 85.0


@pytest.mark.parity
def test_parity_allocation_scorer_java_partial_match(sample_cohort: CohortInput) -> None:
    """Matches AllocationScorerTest.testPartialSkillMatchScore()."""
    trainer = TrainerInput(
        trainer_id=2,
        user_id=4,
        name="Partial",
        skill_set="Java, Python",
        experience_years=3.0,
        available_from=date(2026, 8, 1),
        available_till=date(2026, 12, 31),
        current_workload=2,
        max_workload=5,
    )
    ev = evaluate_trainer(trainer, sample_cohort, previous_cohorts_count=0)
    assert ev.eligible
    assert ev.breakdown is not None
    assert ev.breakdown.skill_score == 20.0
    assert ev.breakdown.workload_score == 9.0


@pytest.mark.parity
def test_parity_seed_data_ranking(seed_trainers: list[TrainerInput], sample_cohort: CohortInput) -> None:
    """Using TrainMate seed trainers on QEA26SD001 (Java, Spring Boot):
    - Trainer 1 (Rahul): skill 40 + avail 20 + workload 12 + exp(5)->10 + prev(0)->3 = 85.0
    - Trainer 2 (Priya): ineligible (Angular/JS)
    - Trainer 3 (Amit Verma): skill 40 + avail 20 + workload 15 + exp(7)->15 + prev(0)->3 = 93.0
    Winner must be Trainer 3 (93.0) when all start with 0 prior cohorts.
    """
    evals = [evaluate_trainer(t, sample_cohort, previous_cohorts_count=0) for t in seed_trainers]
    ranked = rank_evaluations(evals)
    assert [r.trainer.trainer_id for r in ranked] == [3, 1]
    assert ranked[0].total_score == 93.0
    assert ranked[1].total_score == 85.0


@pytest.mark.parity
def test_parity_no_eligible_trainer(seed_trainers: list[TrainerInput]) -> None:
    """QEA26SD003 (Golang, Kubernetes) has no eligible seed trainer."""
    unmatched = CohortInput(
        cohort_id=3,
        cohort_code="QEA26SD003",
        required_skill="Golang, Kubernetes",
        start_date=date(2026, 10, 1),
        end_date=date(2026, 12, 31),
    )
    ranked = rank_evaluations([evaluate_trainer(t, unmatched, 0) for t in seed_trainers])
    assert ranked == []


@pytest.mark.parity
def test_parity_deterministic_tie_breakers() -> None:
    """Tie-breaker order: total_score desc, current_workload asc, experience desc, trainer_id asc."""
    cohort = CohortInput(1, "TIE01", "Java", date(2026, 9, 1), date(2026, 9, 30))
    # Same score (40 + 20 + 12 + 10 + 3 = 85), differ in experience then id
    t_low_exp = TrainerInput(5, 50, "LowExp", "Java", 3.0, date(2026, 8, 1), date(2026, 12, 31), 1, 5)
    t_high_exp_id2 = TrainerInput(2, 51, "HighExp2", "Java", 5.0, date(2026, 8, 1), date(2026, 12, 31), 1, 5)
    t_high_exp_id1 = TrainerInput(1, 52, "HighExp1", "Java", 5.0, date(2026, 8, 1), date(2026, 12, 31), 1, 5)

    ranked = rank_evaluations(
        [
            evaluate_trainer(t_low_exp, cohort, 0),
            evaluate_trainer(t_high_exp_id2, cohort, 0),
            evaluate_trainer(t_high_exp_id1, cohort, 0),
        ]
    )
    assert [r.trainer.trainer_id for r in ranked] == [1, 2, 5]


@pytest.mark.parity
def test_parity_track_record_thresholds() -> None:
    cohort = CohortInput(1, "TR01", "Java", date(2026, 9, 1), date(2026, 9, 30))
    t = TrainerInput(1, 10, "T", "Java", 1.0, date(2026, 8, 1), date(2026, 12, 31), 0, 5)
    assert evaluate_trainer(t, cohort, 0).breakdown.previous_cohorts_score == 3.0  # type: ignore[union-attr]
    assert evaluate_trainer(t, cohort, 2).breakdown.previous_cohorts_score == 5.0  # type: ignore[union-attr]
    assert evaluate_trainer(t, cohort, 5).breakdown.previous_cohorts_score == 8.0  # type: ignore[union-attr]
    assert evaluate_trainer(t, cohort, 6).breakdown.previous_cohorts_score == 10.0  # type: ignore[union-attr]

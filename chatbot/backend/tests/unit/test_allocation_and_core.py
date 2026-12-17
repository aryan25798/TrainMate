"""Unit tests for allocation scoring, fingerprinting, auth, and guardrail."""

from __future__ import annotations

from datetime import date

import pytest
from app.allocation.models import CohortInput, TrainerInput
from app.allocation.scorer import (
    compute_cohort_fingerprint,
    evaluate_trainer,
    parse_skills,
)
from app.auth.jwt_service import TokenVerificationError, create_access_token, decode_access_token
from app.auth.models import CallerContext
from app.auth.passwords import hash_password, is_bcrypt_hash, verify_password
from app.config import Settings
from app.guardrail.hitl import build_hitl_proposal, requires_hitl
from app.guardrail.policy import (
    AuthorizationError,
    assert_cohort_read_access,
    assert_cohort_write_access,
    check_tool_role,
)
from app.guardrail.redaction import redact_dict


@pytest.mark.unit
def test_parse_skills_delimiters_and_trimming() -> None:
    assert parse_skills("Java, Spring Boot; SQL / Docker , ") == [
        "Java",
        "Spring Boot",
        "SQL",
        "Docker",
    ]
    assert parse_skills("   ") == []
    assert parse_skills(None) == []


@pytest.mark.unit
def test_skill_matching_is_exact_case_insensitive_not_substring() -> None:
    cohort = CohortInput(
        cohort_id=10,
        cohort_code="JS01",
        required_skill="Java",
        start_date=date(2026, 9, 1),
        end_date=date(2026, 10, 1),
    )
    js_only = TrainerInput(
        trainer_id=9,
        user_id=99,
        name="JS Trainer",
        skill_set="JavaScript",
        experience_years=6.0,
        available_from=date(2026, 8, 1),
        available_till=date(2026, 12, 31),
        current_workload=0,
        max_workload=5,
    )
    ev = evaluate_trainer(js_only, cohort)
    assert not ev.eligible
    assert "does not match required skills" in (ev.ineligibility_reason or "")


@pytest.mark.unit
def test_experience_truncation_and_null_handling() -> None:
    cohort = CohortInput(
        cohort_id=1,
        cohort_code="C1",
        required_skill="Python",
        start_date=date(2026, 9, 1),
        end_date=date(2026, 9, 30),
    )
    t_null = TrainerInput(1, 10, "A", "Python", None, date(2026, 8, 1), date(2026, 12, 31), 0, 5)
    t_frac = TrainerInput(2, 11, "B", "Python", 5.9, date(2026, 8, 1), date(2026, 12, 31), 0, 5)
    t_six = TrainerInput(3, 12, "C", "Python", 6.0, date(2026, 8, 1), date(2026, 12, 31), 0, 5)

    ev_null = evaluate_trainer(t_null, cohort, previous_cohorts_count=0)
    ev_frac = evaluate_trainer(t_frac, cohort, previous_cohorts_count=0)
    ev_six = evaluate_trainer(t_six, cohort, previous_cohorts_count=0)

    assert ev_null.breakdown is not None and ev_null.breakdown.experience_score == 5.0
    assert ev_frac.breakdown is not None and ev_frac.breakdown.experience_score == 10.0
    assert ev_six.breakdown is not None and ev_six.breakdown.experience_score == 15.0


@pytest.mark.unit
def test_fingerprint_normalization() -> None:
    fp1 = compute_cohort_fingerprint(
        " QEA26SD001 ", "Spring Boot, Java", date(2026, 9, 1), date(2026, 11, 30), " Chennai ", 50
    )
    fp2 = compute_cohort_fingerprint(
        "qea26sd001", "java; spring boot", date(2026, 9, 1), date(2026, 11, 30), "chennai", 50
    )
    assert fp1 == fp2


@pytest.mark.unit
def test_passwords_reject_plaintext_and_verify_bcrypt() -> None:
    assert not is_bcrypt_hash("coach123")
    assert not verify_password("coach123", "coach123")
    hashed = hash_password("coach123", rounds=4)
    assert is_bcrypt_hash(hashed)
    assert verify_password("coach123", hashed)
    assert not verify_password("wrong", hashed)


@pytest.mark.unit
def test_jwt_issue_and_verify(test_settings: Settings, coach_caller: CallerContext) -> None:
    token, ttl = create_access_token(coach_caller, test_settings)
    assert ttl == test_settings.access_token_ttl_seconds
    decoded = decode_access_token(token, test_settings)
    assert decoded == coach_caller

    with pytest.raises(TokenVerificationError):
        decode_access_token(token + "tampered", test_settings)


@pytest.mark.unit
def test_guardrail_matrix_and_hitl(
    admin_caller: CallerContext,
    coach_caller: CallerContext,
    trainer_caller: CallerContext,
) -> None:
    assert check_tool_role(admin_caller, "override_trainer").allowed
    assert not check_tool_role(coach_caller, "override_trainer").allowed
    assert not check_tool_role(trainer_caller, "create_cohort").allowed
    assert check_tool_role(coach_caller, "list_unprocessed_emails").allowed
    assert not check_tool_role(admin_caller, "list_unprocessed_emails").allowed

    assert_cohort_read_access(coach_caller, coach_user_id=1, assigned_trainer_id=2)
    with pytest.raises(AuthorizationError):
        assert_cohort_read_access(coach_caller, coach_user_id=2, assigned_trainer_id=1)
    with pytest.raises(AuthorizationError):
        assert_cohort_write_access(trainer_caller, coach_user_id=1)

    assert requires_hitl("delete_cohort", {"cohort_id": 1})
    assert requires_hitl("change_cohort_status", {"cohort_id": 1, "status": "CANCELLED"})
    assert not requires_hitl("change_cohort_status", {"cohort_id": 1, "status": "ACTIVE"})
    proposal = build_hitl_proposal(
        "delete_cohort",
        {"cohort_id": 1},
        {"cohort_code": "QEA26SD001", "assigned_trainer_name": "Rahul", "trainer_workload": 2, "notification_count": 3},
    )
    assert "QEA26SD001" in proposal.consequence_summary
    assert "2 -> 1" in proposal.consequence_summary


@pytest.mark.unit
def test_redaction_strips_secrets_and_emails() -> None:
    redacted = redact_dict({"password": "secret", "email": "coach01@cognizant.com", "token": "abc"})
    assert redacted["password"] == "[REDACTED]"
    assert redacted["token"] == "[REDACTED]"
    assert "coach01@cognizant.com" not in str(redacted["email"])

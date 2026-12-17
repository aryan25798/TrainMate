"""Shared pytest fixtures for unit, parity, security, and evaluation tests."""

from __future__ import annotations

import asyncio
import os
import sys
from collections.abc import Iterator
from datetime import date

import pytest

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())  # type: ignore[attr-defined]

# Ensure Settings() validates during test module collection even before fixtures run
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault(
    "DATABASE_URL",
    os.environ.get("TEST_DATABASE_URL", "postgresql://postgres:testpass@localhost:5432/trainmate_test"),
)
os.environ.setdefault(
    "DATABASE_DIRECT_URL",
    os.environ.get("TEST_DATABASE_URL", "postgresql://postgres:testpass@localhost:5432/trainmate_test"),
)
os.environ.setdefault("JWT_SECRET_KEY", "test-jwt-secret-key-at-least-32-chars-long-0001")
from app.allocation.models import CohortInput, TrainerInput
from app.auth.models import CallerContext, Role
from app.config import Settings, get_settings


@pytest.fixture(autouse=True)
def _test_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Provide deterministic valid settings for unit tests without real secrets."""
    defaults = {
        "APP_ENV": "test",
        "DATABASE_URL": os.environ.get(
            "TEST_DATABASE_URL",
            "postgresql://postgres:testpass@localhost:5432/trainmate_test",
        ),
        "DATABASE_DIRECT_URL": os.environ.get(
            "TEST_DATABASE_URL",
            "postgresql://postgres:testpass@localhost:5432/trainmate_test",
        ),
        "JWT_SECRET_KEY": "test-jwt-secret-key-at-least-32-chars-long-0001",
        "JWT_ISSUER": "trainmate-chatbot",
        "JWT_AUDIENCE": "trainmate-chatbot-web",
        "LLM_PROVIDER": "openai",
        "OPENAI_API_KEY": "sk-test-placeholder-not-real",
        "EMAIL_SENDER_ALLOWLIST": "aryan@gmail.com",
        "DB_SET_CHATBOT_ROLE": "false",
    }
    for k, v in defaults.items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def test_settings() -> Settings:
    return get_settings()


@pytest.fixture
def admin_caller() -> CallerContext:
    return CallerContext(
        user_id=6,
        email="admin01@cognizant.com",
        name="Admin User",
        role=Role.ADMIN,
        available_roles=(Role.ADMIN,),
    )


@pytest.fixture
def coach_caller() -> CallerContext:
    return CallerContext(
        user_id=1,
        email="coach01@cognizant.com",
        name="Amit Sharma",
        role=Role.COACH,
        available_roles=(Role.COACH,),
        coach_id=1,
    )


@pytest.fixture
def trainer_caller() -> CallerContext:
    return CallerContext(
        user_id=3,
        email="trainer01@cognizant.com",
        name="Rahul Kumar",
        role=Role.TRAINER,
        available_roles=(Role.TRAINER,),
        trainer_id=1,
    )


@pytest.fixture
def seed_trainers() -> list[TrainerInput]:
    """Exact trainers from TrainMate V2__seed_initial_data.sql."""
    return [
        TrainerInput(
            trainer_id=1,
            user_id=3,
            name="Rahul Kumar",
            skill_set="Java, Spring Boot, SQL",
            experience_years=5.0,
            available_from=date(2026, 8, 1),
            available_till=date(2026, 12, 31),
            current_workload=1,
            max_workload=5,
        ),
        TrainerInput(
            trainer_id=2,
            user_id=4,
            name="Priya Sharma",
            skill_set="Angular, JavaScript, HTML, CSS",
            experience_years=4.0,
            available_from=date(2026, 8, 1),
            available_till=date(2026, 12, 31),
            current_workload=1,
            max_workload=5,
        ),
        TrainerInput(
            trainer_id=3,
            user_id=5,
            name="Amit Verma",
            skill_set="Spring Boot, Java, Microservices",
            experience_years=7.0,
            available_from=date(2026, 8, 1),
            available_till=date(2026, 12, 31),
            current_workload=0,
            max_workload=5,
        ),
    ]


@pytest.fixture
def sample_cohort() -> CohortInput:
    return CohortInput(
        cohort_id=1,
        cohort_code="QEA26SD001",
        required_skill="Java, Spring Boot",
        start_date=date(2026, 9, 1),
        end_date=date(2026, 11, 30),
        location="Chennai",
        trainee_count=50,
    )

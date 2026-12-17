"""Verified caller context and auth domain models."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class Role(StrEnum):
    ADMIN = "ADMIN"
    COACH = "COACH"
    TRAINER = "TRAINER"


class CallerContext(BaseModel):
    """Server-verified caller identity derived solely from a verified JWT."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    user_id: int = Field(gt=0)
    email: str = Field(min_length=3, max_length=150)
    name: str = Field(min_length=1, max_length=100)
    role: Role
    available_roles: tuple[Role, ...] = ()
    coach_id: int | None = None
    trainer_id: int | None = None

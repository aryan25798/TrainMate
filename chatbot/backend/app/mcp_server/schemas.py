"""Strict Pydantic v2 schemas and typed error model for all 23 MCP tools."""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ToolErrorCode(StrEnum):
    VALIDATION_ERROR = "validation_error"
    FORBIDDEN = "forbidden"
    NOT_FOUND = "not_found"
    CONFLICT = "conflict"
    CONFIRMATION_REQUIRED = "confirmation_required"
    TRANSIENT = "transient"


class ToolErrorModel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: ToolErrorCode
    message: str
    details: dict[str, Any] | None = None


class ToolExecutionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ok: bool
    tool_name: str
    data: dict[str, Any] | None = None
    error: ToolErrorModel | None = None
    cards: list[dict[str, Any]] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Cohort tool schemas
# ---------------------------------------------------------------------------
class SearchCohortsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str | None = Field(default=None, max_length=120)
    status: Literal["PENDING", "PROCESSING", "ASSIGNED", "UNASSIGNED", "ACTIVE", "COMPLETED", "CANCELLED"] | None = None
    service_line: str | None = Field(default=None, max_length=100)
    limit: int = Field(default=20, ge=1, le=50)
    offset: int = Field(default=0, ge=0, le=1000)


class GetCohortInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cohort_id: int | None = Field(default=None, gt=0)
    cohort_code: str | None = Field(default=None, min_length=1, max_length=30)

    @model_validator(mode="after")
    def require_identifier(self) -> GetCohortInput:
        if self.cohort_id is None and not self.cohort_code:
            raise ValueError("Provide either cohort_id or cohort_code")
        return self


class CreateCohortInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cohort_code: str = Field(min_length=2, max_length=30)
    service_line: str = Field(min_length=1, max_length=100)
    stream: str = Field(min_length=1, max_length=100)
    required_skill: str = Field(min_length=1, max_length=300)
    trainee_count: int = Field(ge=1, le=1000)
    start_date: date
    end_date: date
    location: str = Field(min_length=1, max_length=100)
    vertical: str = Field(default="General", min_length=1, max_length=100)

    @model_validator(mode="after")
    def check_dates(self) -> CreateCohortInput:
        if self.end_date < self.start_date:
            raise ValueError("end_date cannot be before start_date")
        return self


class UpdateCohortInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cohort_id: int = Field(gt=0)
    expected_version: int = Field(ge=0)
    service_line: str | None = Field(default=None, min_length=1, max_length=100)
    stream: str | None = Field(default=None, min_length=1, max_length=100)
    required_skill: str | None = Field(default=None, min_length=1, max_length=300)
    trainee_count: int | None = Field(default=None, ge=1, le=1000)
    start_date: date | None = None
    end_date: date | None = None
    location: str | None = Field(default=None, min_length=1, max_length=100)
    vertical: str | None = Field(default=None, min_length=1, max_length=100)


class ChangeCohortStatusInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cohort_id: int = Field(gt=0)
    expected_version: int | None = Field(default=None, ge=0)
    status: str = Field(min_length=1, max_length=30)


class DeleteCohortInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cohort_id: int = Field(gt=0)
    expected_version: int | None = Field(default=None, ge=0)


# ---------------------------------------------------------------------------
# Allocation tool schemas
# ---------------------------------------------------------------------------
class RunAllocationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cohort_id: int = Field(gt=0)


class ExplainAllocationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cohort_id: int = Field(gt=0)


class ReallocateCohortInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cohort_id: int = Field(gt=0)


class OverrideTrainerInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cohort_id: int = Field(gt=0)
    new_trainer_id: int = Field(gt=0)
    reason: str = Field(min_length=3, max_length=500)


# ---------------------------------------------------------------------------
# Trainer tool schemas
# ---------------------------------------------------------------------------
class SearchTrainersInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str | None = Field(default=None, max_length=120)
    skill: str | None = Field(default=None, max_length=100)
    only_available: bool = False
    limit: int = Field(default=20, ge=1, le=50)
    offset: int = Field(default=0, ge=0, le=1000)


class GetTrainerCapacityInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    trainer_id: int | None = Field(default=None, gt=0)


class CheckTrainerEligibilityInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    trainer_id: int = Field(gt=0)
    cohort_id: int = Field(gt=0)


class SetTrainerAvailabilityInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    trainer_id: int = Field(gt=0)
    available: bool
    available_from: date | None = None
    available_till: date | None = None


# ---------------------------------------------------------------------------
# Email intake tool schemas
# ---------------------------------------------------------------------------
class ListUnprocessedEmailsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CheckDuplicateCohortInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email_id: int | None = Field(default=None, gt=0)
    cohort_code: str | None = Field(default=None, min_length=1, max_length=30)
    fingerprint: str | None = Field(default=None, min_length=10, max_length=64)


class RecordSyncOutcomeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email_id: int = Field(gt=0)
    outcome: Literal["CREATED", "SKIPPED_DUPLICATE", "REJECTED_INCOMPLETE", "REJECTED_SENDER", "FAILED"]
    cohort_id: int | None = Field(default=None, gt=0)
    cohort_code: str | None = Field(default=None, max_length=30)
    fingerprint: str | None = Field(default=None, max_length=64)
    details: dict[str, Any] = Field(default_factory=dict)


class SendSimulatedEmailInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    recipient_coach_user_id: int = Field(gt=0)
    subject: str = Field(min_length=2, max_length=255)
    body: str = Field(min_length=5, max_length=8000)


# ---------------------------------------------------------------------------
# Notifications & Reports schemas
# ---------------------------------------------------------------------------
class GetUnreadCountInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ListNotificationsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    unread_only: bool = False
    limit: int = Field(default=20, ge=1, le=50)
    offset: int = Field(default=0, ge=0, le=1000)


class MarkNotificationsReadInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    notification_ids: list[int] | None = Field(default=None, max_length=100)


class GetDashboardSummaryInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GetAllocationSummaryInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

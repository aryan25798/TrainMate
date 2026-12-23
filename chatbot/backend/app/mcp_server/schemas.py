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
    INTERNAL = "internal"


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
    coach_user_id: int | None = Field(default=None, gt=0)
    leave_unassigned: bool = False
    source: Literal["chat", "form"] = "chat"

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


class OverrideCohortStatusInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cohort_id: int = Field(gt=0)
    status: Literal["PENDING", "PROCESSING", "ASSIGNED", "UNASSIGNED", "ACTIVE", "COMPLETED", "CANCELLED"]
    reason: str = Field(min_length=3, max_length=500)
    trainer_id: int | None = Field(default=None, gt=0)
    expected_version: int | None = Field(default=None, ge=0)


class CohortBulkUpdateEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cohort_id: int = Field(gt=0)
    expected_version: int | None = Field(default=None, ge=0)
    service_line: str | None = Field(default=None, min_length=1, max_length=100)
    stream: str | None = Field(default=None, min_length=1, max_length=100)
    required_skill: str | None = Field(default=None, min_length=1, max_length=300)
    trainee_count: int | None = Field(default=None, ge=1, le=1000)
    start_date: date | None = None
    end_date: date | None = None
    location: str | None = Field(default=None, min_length=1, max_length=100)
    vertical: str | None = Field(default=None, min_length=1, max_length=100)


class UpdateCohortsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    updates: list[CohortBulkUpdateEntry] = Field(min_length=1, max_length=25)


class DeleteCohortInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cohort_id: int = Field(gt=0)
    expected_version: int | None = Field(default=None, ge=0)


class DeleteCohortsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cohort_ids: list[int] = Field(min_length=1, max_length=25)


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


class ListTrainersInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str | None = Field(default=None, max_length=120)
    skill: str | None = Field(default=None, max_length=100)
    only_available: bool = False
    limit: int = Field(default=50, ge=1, le=50)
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


class CreateTrainerInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=100)
    email: str = Field(min_length=3, max_length=150)
    password: str = Field(min_length=6, max_length=255)
    skill_set: str = Field(min_length=1, max_length=500)
    experience_years: float = Field(default=0.0, ge=0.0, le=60.0)
    available_from: date
    available_till: date
    max_workload: int = Field(default=5, ge=1, le=50)

    @model_validator(mode="after")
    def check_dates(self) -> CreateTrainerInput:
        if self.available_till < self.available_from:
            raise ValueError("available_till cannot be before available_from")
        return self


class TrainerBulkUpdateEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    trainer_id: int = Field(gt=0)
    name: str | None = Field(default=None, min_length=1, max_length=100)
    email: str | None = Field(default=None, min_length=3, max_length=150)
    skill_set: str | None = Field(default=None, min_length=1, max_length=500)
    experience_years: float | None = Field(default=None, ge=0.0, le=60.0)
    available_from: date | None = None
    available_till: date | None = None
    max_workload: int | None = Field(default=None, ge=1, le=50)


class UpdateTrainersInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    updates: list[TrainerBulkUpdateEntry] = Field(min_length=1, max_length=25)


class DeleteTrainerInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    trainer_id: int = Field(gt=0)
    requested_name: str | None = Field(default=None, max_length=120)
    include_linked_user: bool = False


class RestoreTrainerInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    trainer_id: int = Field(gt=0)


class RestoreCohortInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cohort_id: int = Field(gt=0)


# ---------------------------------------------------------------------------
# User tool schemas (ADMIN only)
# ---------------------------------------------------------------------------
class ListUsersInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str | None = Field(default=None, max_length=120)
    role: Literal["ADMIN", "COACH", "TRAINER"] | None = None
    limit: int = Field(default=30, ge=1, le=50)
    offset: int = Field(default=0, ge=0, le=1000)


class ListCoachesInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str | None = Field(default=None, max_length=120)
    limit: int = Field(default=100, ge=1, le=200)
    offset: int = Field(default=0, ge=0, le=5000)


class CreateUserInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=100)
    email: str = Field(min_length=3, max_length=150)
    password: str | None = Field(default=None, min_length=6, max_length=255)
    role: Literal["ADMIN", "COACH", "TRAINER"]


class UpdateUserInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: int = Field(gt=0)
    name: str | None = Field(default=None, min_length=1, max_length=100)
    email: str | None = Field(default=None, min_length=3, max_length=150)
    role: Literal["ADMIN", "COACH", "TRAINER"] | None = None
    active: bool | None = None
    confirm_email_change: bool = False


class DeleteUserInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: int = Field(gt=0)
    include_linked_trainer: bool = False


class ResetUserPasswordInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: int = Field(gt=0)
    new_password: str | None = Field(default=None, min_length=6, max_length=255)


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


class CreateNotificationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    receiver_user_id: int = Field(gt=0)
    cohort_id: int | None = Field(default=None, gt=0)
    notification_type: str = Field(min_length=2, max_length=50)
    message: str = Field(min_length=1, max_length=500)


class DeleteNotificationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    notification_id: int = Field(gt=0)


class ListAuditLogsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    actor_user_id: int | None = Field(default=None, gt=0)
    tool_name: str | None = Field(default=None, max_length=100)
    date_from: str | None = Field(default=None, max_length=40)
    date_to: str | None = Field(default=None, max_length=40)
    limit: int = Field(default=30, ge=1, le=50)
    before_id: int | None = Field(default=None, gt=0)


class GetCurrentDateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CalculateDateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    base_date: date
    days: int = Field(default=0, ge=-36500, le=36500)
    months: int = Field(default=0, ge=-1200, le=1200)
    years: int = Field(default=0, ge=-100, le=100)


class SelectRecordsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entity: Literal["trainer", "cohort", "email"]
    filters: dict[str, Any] = Field(default_factory=dict)
    cursor: str | None = Field(default=None, max_length=128)
    page_size: int = Field(default=25, ge=1, le=25)
    thread_id: str | None = Field(default=None, max_length=128)


class ProposeBulkChangeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entity: Literal["trainer", "cohort", "email"]
    operation: Literal[
        "create_trainers",
        "create_cohorts",
        "update_trainers",
        "update_cohorts",
        "change_cohort_status",
        "assign_trainer",
        "extend_dates",
        "soft_delete",
        "hard_delete",
        "restore",
        "email_sync",
    ]
    snapshot_id: str | None = Field(default=None, max_length=64)
    values: dict[str, Any] = Field(default_factory=dict)
    rows: list[dict[str, Any]] = Field(default_factory=list, max_length=10000)
    batch_offset: int = Field(default=0, ge=0)
    batch_limit: int | None = Field(default=None, ge=1, le=10000)
    scope_confirmed: bool = False
    reason: str = Field(default="", max_length=500)
    result_set_id: str | None = Field(default=None, max_length=64)


class GetBulkJobStatusInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_id: str = Field(min_length=8, max_length=64)


class StageBulkWriteInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation: Literal["create", "update"]
    entity: Literal["cohort", "trainer"]
    rows: list[dict[str, Any]] = Field(default_factory=list, max_length=10000)
    snapshot_id: str | None = Field(default=None, max_length=64)
    values: dict[str, Any] = Field(default_factory=dict)
    batch_offset: int = Field(default=0, ge=0)
    batch_limit: int | None = Field(default=None, ge=1, le=10000)
    reason: str = Field(default="", max_length=500)


class ResolveTargetInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entity: Literal["trainer", "cohort"]
    query: str = Field(min_length=1, max_length=120)
    thread_id: str | None = Field(default=None, max_length=128)


class ReadBackInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entity: Literal["trainer", "cohort"]
    ids: list[int] = Field(default_factory=list, max_length=100)
    job_id: str | None = Field(default=None, max_length=64)

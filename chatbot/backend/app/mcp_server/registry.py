"""Central registry of all 23 MCP tools, schemas, descriptions, and handlers."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from psycopg import AsyncConnection
from pydantic import BaseModel

from app.auth.models import CallerContext
from app.mcp_server import (
    allocation_tools,
    cohort_tools,
    email_tools,
    notification_report_tools,
    trainer_tools,
)
from app.mcp_server.schemas import (
    ChangeCohortStatusInput,
    CheckDuplicateCohortInput,
    CheckTrainerEligibilityInput,
    CreateCohortInput,
    DeleteCohortInput,
    ExplainAllocationInput,
    GetAllocationSummaryInput,
    GetCohortInput,
    GetDashboardSummaryInput,
    GetTrainerCapacityInput,
    GetUnreadCountInput,
    ListNotificationsInput,
    ListUnprocessedEmailsInput,
    MarkNotificationsReadInput,
    OverrideTrainerInput,
    ReallocateCohortInput,
    RecordSyncOutcomeInput,
    RunAllocationInput,
    SearchCohortsInput,
    SearchTrainersInput,
    SendSimulatedEmailInput,
    SetTrainerAvailabilityInput,
    ToolExecutionResult,
    UpdateCohortInput,
)

ToolHandler = Callable[[AsyncConnection[dict[str, Any]], CallerContext, Any], Awaitable[ToolExecutionResult]]


@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    description: str
    input_model: type[BaseModel]
    handler: ToolHandler
    is_mutating: bool


TOOL_REGISTRY: dict[str, ToolSpec] = {
    # Cohort tools
    "search_cohorts": ToolSpec(
        name="search_cohorts",
        description="Search cohorts visible to the signed-in user by query text, status, or service line.",
        input_model=SearchCohortsInput,
        handler=cohort_tools.tool_search_cohorts,
        is_mutating=False,
    ),
    "get_cohort": ToolSpec(
        name="get_cohort",
        description="Fetch complete details for a single cohort by cohort_id or cohort_code.",
        input_model=GetCohortInput,
        handler=cohort_tools.tool_get_cohort,
        is_mutating=False,
    ),
    "create_cohort": ToolSpec(
        name="create_cohort",
        description="Create a new cohort owned by the caller and automatically run trainer allocation.",
        input_model=CreateCohortInput,
        handler=cohort_tools.tool_create_cohort,
        is_mutating=True,
    ),
    "update_cohort": ToolSpec(
        name="update_cohort",
        description=(
            "Update cohort fields using optimistic locking (requires expected_version). "
            "Reallocates if skills/dates invalidate the assigned trainer."
        ),
        input_model=UpdateCohortInput,
        handler=cohort_tools.tool_update_cohort,
        is_mutating=True,
    ),
    "change_cohort_status": ToolSpec(
        name="change_cohort_status",
        description=(
            "Manually change cohort status to ACTIVE, COMPLETED, or CANCELLED. "
            "CANCELLED requires confirmation and releases the assigned trainer."
        ),
        input_model=ChangeCohortStatusInput,
        handler=cohort_tools.tool_change_cohort_status,
        is_mutating=True,
    ),
    "delete_cohort": ToolSpec(
        name="delete_cohort",
        description=(
            "Admin only (requires confirmation). Permanently delete a cohort, "
            "release trainer workload, and remove linked notifications."
        ),
        input_model=DeleteCohortInput,
        handler=cohort_tools.tool_delete_cohort,
        is_mutating=True,
    ),
    # Allocation tools
    "run_allocation": ToolSpec(
        name="run_allocation",
        description="Run the deterministic 100-point trainer allocation engine on an unassigned/pending cohort.",
        input_model=RunAllocationInput,
        handler=allocation_tools.tool_run_allocation,
        is_mutating=True,
    ),
    "explain_allocation": ToolSpec(
        name="explain_allocation",
        description="Return the 100-point score breakdown and ranked eligible trainer candidates for a cohort.",
        input_model=ExplainAllocationInput,
        handler=allocation_tools.tool_explain_allocation,
        is_mutating=False,
    ),
    "reallocate_cohort": ToolSpec(
        name="reallocate_cohort",
        description="Release the currently assigned trainer (if any) and re-run automatic trainer allocation.",
        input_model=ReallocateCohortInput,
        handler=allocation_tools.tool_reallocate_cohort,
        is_mutating=True,
    ),
    "override_trainer": ToolSpec(
        name="override_trainer",
        description=(
            "Admin only (requires confirmation and written reason). "
            "Manually assign a specific eligible trainer and adjust workloads atomically."
        ),
        input_model=OverrideTrainerInput,
        handler=allocation_tools.tool_override_trainer,
        is_mutating=True,
    ),
    # Trainer tools
    "search_trainers": ToolSpec(
        name="search_trainers",
        description="Search trainers visible to the caller by name, email, skill, or availability.",
        input_model=SearchTrainersInput,
        handler=trainer_tools.tool_search_trainers,
        is_mutating=False,
    ),
    "get_trainer_capacity": ToolSpec(
        name="get_trainer_capacity",
        description="Inspect workload ratio (current/max) and availability window for one trainer or visible trainers.",
        input_model=GetTrainerCapacityInput,
        handler=trainer_tools.tool_get_trainer_capacity,
        is_mutating=False,
    ),
    "check_trainer_eligibility": ToolSpec(
        name="check_trainer_eligibility",
        description=(
            "Evaluate a specific trainer's eligibility and 100-point score against a cohort without mutating state."
        ),
        input_model=CheckTrainerEligibilityInput,
        handler=trainer_tools.tool_check_trainer_eligibility,
        is_mutating=False,
    ),
    "set_trainer_availability": ToolSpec(
        name="set_trainer_availability",
        description="Admin only (requires confirmation). Update a trainer's availability status and date window.",
        input_model=SetTrainerAvailabilityInput,
        handler=trainer_tools.tool_set_trainer_availability,
        is_mutating=True,
    ),
    # Email intake tools
    "list_unprocessed_emails": ToolSpec(
        name="list_unprocessed_emails",
        description="Coach only. List unprocessed Admin intake emails addressed to the signed-in Coach.",
        input_model=ListUnprocessedEmailsInput,
        handler=email_tools.tool_list_unprocessed_emails,
        is_mutating=False,
    ),
    "check_duplicate_cohort": ToolSpec(
        name="check_duplicate_cohort",
        description="Check if an email_id, cohort_code, or normalized cohort fingerprint already exists.",
        input_model=CheckDuplicateCohortInput,
        handler=email_tools.tool_check_duplicate_cohort,
        is_mutating=False,
    ),
    "record_sync_outcome": ToolSpec(
        name="record_sync_outcome",
        description="Coach only. Record an email sync processing outcome in chatbot.email_cohort_sync_log.",
        input_model=RecordSyncOutcomeInput,
        handler=email_tools.tool_record_sync_outcome,
        is_mutating=True,
    ),
    "send_simulated_email": ToolSpec(
        name="send_simulated_email",
        description="Admin only. Send a simulated cohort request email to a Coach inbox.",
        input_model=SendSimulatedEmailInput,
        handler=email_tools.tool_send_simulated_email,
        is_mutating=True,
    ),
    # Notifications & reporting tools
    "get_unread_count": ToolSpec(
        name="get_unread_count",
        description="Get unread notification count for the signed-in user.",
        input_model=GetUnreadCountInput,
        handler=notification_report_tools.tool_get_unread_count,
        is_mutating=False,
    ),
    "list_notifications": ToolSpec(
        name="list_notifications",
        description="List notifications for the signed-in user (optionally unread only).",
        input_model=ListNotificationsInput,
        handler=notification_report_tools.tool_list_notifications,
        is_mutating=False,
    ),
    "mark_notifications_read": ToolSpec(
        name="mark_notifications_read",
        description="Mark specific notification IDs or all notifications as read for the signed-in user.",
        input_model=MarkNotificationsReadInput,
        handler=notification_report_tools.tool_mark_notifications_read,
        is_mutating=True,
    ),
    "get_dashboard_summary": ToolSpec(
        name="get_dashboard_summary",
        description="Return live role-scoped cohort and trainer summary counts.",
        input_model=GetDashboardSummaryInput,
        handler=notification_report_tools.tool_get_dashboard_summary,
        is_mutating=False,
    ),
    "get_allocation_summary": ToolSpec(
        name="get_allocation_summary",
        description="Return live role-scoped allocation breakdown (automatic vs override, average score).",
        input_model=GetAllocationSummaryInput,
        handler=notification_report_tools.tool_get_allocation_summary,
        is_mutating=False,
    ),
}

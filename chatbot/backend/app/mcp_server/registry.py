"""Central registry of all MCP tools, access pools, schemas, descriptions, and handlers."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Literal

from psycopg import AsyncConnection
from pydantic import BaseModel

from app.auth.models import CallerContext
from app.mcp_server import (
    allocation_tools,
    bulk_tools,
    cohort_tools,
    email_tools,
    notification_report_tools,
    trainer_tools,
    user_tools,
    utility_tools,
)
from app.mcp_server.schemas import (
    CalculateDateInput,
    ChangeCohortStatusInput,
    CheckDuplicateCohortInput,
    CheckTrainerEligibilityInput,
    CreateCohortInput,
    CreateNotificationInput,
    CreateTrainerInput,
    CreateUserInput,
    DeleteCohortInput,
    DeleteCohortsInput,
    DeleteNotificationInput,
    DeleteTrainerInput,
    DeleteUserInput,
    ExplainAllocationInput,
    GetAllocationSummaryInput,
    GetBulkJobStatusInput,
    GetCohortInput,
    GetCurrentDateInput,
    GetDashboardSummaryInput,
    GetTrainerCapacityInput,
    GetUnreadCountInput,
    ListAuditLogsInput,
    ListCoachesInput,
    ListNotificationsInput,
    ListTrainersInput,
    ListUnprocessedEmailsInput,
    ListUsersInput,
    MarkNotificationsReadInput,
    OverrideCohortStatusInput,
    OverrideTrainerInput,
    ProposeBulkChangeInput,
    ReadBackInput,
    ReallocateCohortInput,
    RecordSyncOutcomeInput,
    ResetUserPasswordInput,
    ResolveTargetInput,
    RestoreCohortInput,
    RestoreTrainerInput,
    RunAllocationInput,
    SearchCohortsInput,
    SearchTrainersInput,
    SelectRecordsInput,
    SendSimulatedEmailInput,
    SetTrainerAvailabilityInput,
    StageBulkWriteInput,
    ToolExecutionResult,
    UpdateCohortInput,
    UpdateCohortsInput,
    UpdateTrainersInput,
    UpdateUserInput,
)

ToolHandler = Callable[[AsyncConnection[dict[str, Any]], CallerContext, Any], Awaitable[ToolExecutionResult]]


@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    description: str
    input_model: type[BaseModel]
    handler: ToolHandler
    is_mutating: bool
    access: Literal["read", "write"]


TOOL_REGISTRY: dict[str, ToolSpec] = {
    # Cohort tools
    "search_cohorts": ToolSpec(
        name="search_cohorts",
        description="Search cohorts visible to the signed-in user by query text, status, or service line.",
        input_model=SearchCohortsInput,
        handler=cohort_tools.tool_search_cohorts,
        is_mutating=False,
        access="read",
    ),
    "get_cohort": ToolSpec(
        name="get_cohort",
        description="Fetch complete details for a single cohort by cohort_id or cohort_code.",
        input_model=GetCohortInput,
        handler=cohort_tools.tool_get_cohort,
        is_mutating=False,
        access="read",
    ),
    "create_cohort": ToolSpec(
        name="create_cohort",
        description="Create a new cohort owned by the caller and automatically run trainer allocation.",
        input_model=CreateCohortInput,
        handler=cohort_tools.tool_create_cohort,
        is_mutating=True,
        access="write",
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
        access="write",
    ),
    "update_cohorts": ToolSpec(
        name="update_cohorts",
        description=(
            "Bulk update 1 to 25 cohorts in one atomic transaction with explicit field values. "
            "Requires confirmation and shows old -> new values for every row."
        ),
        input_model=UpdateCohortsInput,
        handler=cohort_tools.tool_update_cohorts,
        is_mutating=True,
        access="write",
    ),
    "change_cohort_status": ToolSpec(
        name="change_cohort_status",
        description=(
            "Coach manual status change to ACTIVE, COMPLETED, or CANCELLED. "
            "CANCELLED requires confirmation and releases the assigned trainer."
        ),
        input_model=ChangeCohortStatusInput,
        handler=cohort_tools.tool_change_cohort_status,
        is_mutating=True,
        access="write",
    ),
    "override_cohort_status": ToolSpec(
        name="override_cohort_status",
        description=(
            "Admin only. Override cohort status to any of the 7 statuses with a written reason. "
            "Automatically releases trainers or enforces trainer_id on ASSIGNED."
        ),
        input_model=OverrideCohortStatusInput,
        handler=cohort_tools.tool_override_cohort_status,
        is_mutating=True,
        access="write",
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
        access="write",
    ),
    "delete_cohorts": ToolSpec(
        name="delete_cohorts",
        description=(
            "Admin only (requires confirmation). Bulk delete 1 to 25 cohorts in one transaction, "
            "releasing trainer workloads and removing linked notifications."
        ),
        input_model=DeleteCohortsInput,
        handler=cohort_tools.tool_delete_cohorts,
        is_mutating=True,
        access="write",
    ),
    "restore_cohort": ToolSpec(
        name="restore_cohort",
        description="Admin only (requires confirmation). Restore a soft-deleted cohort back to active status.",
        input_model=RestoreCohortInput,
        handler=cohort_tools.tool_restore_cohort,
        is_mutating=True,
        access="write",
    ),
    # Allocation tools
    "run_allocation": ToolSpec(
        name="run_allocation",
        description="Run the deterministic 100-point trainer allocation engine on an unassigned/pending cohort.",
        input_model=RunAllocationInput,
        handler=allocation_tools.tool_run_allocation,
        is_mutating=True,
        access="write",
    ),
    "explain_allocation": ToolSpec(
        name="explain_allocation",
        description="Return the 100-point score breakdown and ranked eligible trainer candidates for a cohort.",
        input_model=ExplainAllocationInput,
        handler=allocation_tools.tool_explain_allocation,
        is_mutating=False,
        access="read",
    ),
    "reallocate_cohort": ToolSpec(
        name="reallocate_cohort",
        description="Release the currently assigned trainer (if any) and re-run automatic trainer allocation.",
        input_model=ReallocateCohortInput,
        handler=allocation_tools.tool_reallocate_cohort,
        is_mutating=True,
        access="write",
    ),
    "override_trainer": ToolSpec(
        name="override_trainer",
        description=(
            "Admin only (requires confirmation and written reason). Assign any existing trainer to any cohort, "
            "bypassing automatic eligibility gates while surfacing skill/date/workload warnings."
        ),
        input_model=OverrideTrainerInput,
        handler=allocation_tools.tool_override_trainer,
        is_mutating=True,
        access="write",
    ),
    # Trainer tools
    "search_trainers": ToolSpec(
        name="search_trainers",
        description="Search trainers visible to the caller by name, email, skill, or availability.",
        input_model=SearchTrainersInput,
        handler=trainer_tools.tool_search_trainers,
        is_mutating=False,
        access="read",
    ),
    "list_trainers": ToolSpec(
        name="list_trainers",
        description="List all trainers visible to the caller with current dates, skills, workload, and version.",
        input_model=ListTrainersInput,
        handler=trainer_tools.tool_list_trainers,
        is_mutating=False,
        access="read",
    ),
    "get_trainer_capacity": ToolSpec(
        name="get_trainer_capacity",
        description="Inspect workload ratio (current/max) and availability window for one trainer or visible trainers.",
        input_model=GetTrainerCapacityInput,
        handler=trainer_tools.tool_get_trainer_capacity,
        is_mutating=False,
        access="read",
    ),
    "check_trainer_eligibility": ToolSpec(
        name="check_trainer_eligibility",
        description=(
            "Evaluate a specific trainer's eligibility and 100-point score against a cohort without mutating state."
        ),
        input_model=CheckTrainerEligibilityInput,
        handler=trainer_tools.tool_check_trainer_eligibility,
        is_mutating=False,
        access="read",
    ),
    "create_trainer": ToolSpec(
        name="create_trainer",
        description="Admin only. Create a new trainer user (bcrypt password) and trainer profile in one transaction.",
        input_model=CreateTrainerInput,
        handler=trainer_tools.tool_create_trainer,
        is_mutating=True,
        access="write",
    ),
    "update_trainers": ToolSpec(
        name="update_trainers",
        description=(
            "Admin only (requires confirmation). Bulk update 1 to 25 trainers with explicit field values "
            "(available_from, available_till, skill_set, experience_years, max_workload, name, email) "
            "in one transaction."
        ),
        input_model=UpdateTrainersInput,
        handler=trainer_tools.tool_update_trainers,
        is_mutating=True,
        access="write",
    ),
    "delete_trainer": ToolSpec(
        name="delete_trainer",
        description=(
            "Admin only (requires confirmation). Soft-delete a trainer (restorable). "
            "Blocked if assigned to open cohorts. Does not deactivate the linked user unless requested."
        ),
        input_model=DeleteTrainerInput,
        handler=trainer_tools.tool_delete_trainer,
        is_mutating=True,
        access="write",
    ),
    "restore_trainer": ToolSpec(
        name="restore_trainer",
        description="Admin only (requires confirmation). Restore a soft-deleted trainer back to active status.",
        input_model=RestoreTrainerInput,
        handler=trainer_tools.tool_restore_trainer,
        is_mutating=True,
        access="write",
    ),
    "set_trainer_availability": ToolSpec(
        name="set_trainer_availability",
        description=(
            "Admin only (requires confirmation). Update a single trainer's availability status and date window."
        ),
        input_model=SetTrainerAvailabilityInput,
        handler=trainer_tools.tool_set_trainer_availability,
        is_mutating=True,
        access="write",
    ),
    # User management tools (Admin only)
    "list_users": ToolSpec(
        name="list_users",
        description="Admin only. List user accounts (never returns password hashes).",
        input_model=ListUsersInput,
        handler=user_tools.tool_list_users,
        is_mutating=False,
        access="read",
    ),
    "create_user": ToolSpec(
        name="create_user",
        description="Admin only. Create a new user account with a bcrypt-hashed password.",
        input_model=CreateUserInput,
        handler=user_tools.tool_create_user,
        is_mutating=True,
        access="write",
    ),
    "update_user": ToolSpec(
        name="update_user",
        description="Admin only. Update user name, email, or role (role changes require confirmation).",
        input_model=UpdateUserInput,
        handler=user_tools.tool_update_user,
        is_mutating=True,
        access="write",
    ),
    "delete_user": ToolSpec(
        name="delete_user",
        description="Admin only (requires confirmation). Delete a user account (cannot delete self or last Admin).",
        input_model=DeleteUserInput,
        handler=user_tools.tool_delete_user,
        is_mutating=True,
        access="write",
    ),
    "reset_user_password": ToolSpec(
        name="reset_user_password",
        description="Admin only. Reset a user's password to a new bcrypt-hashed value.",
        input_model=ResetUserPasswordInput,
        handler=user_tools.tool_reset_user_password,
        is_mutating=True,
        access="write",
    ),
    # Email intake tools
    "list_unprocessed_emails": ToolSpec(
        name="list_unprocessed_emails",
        description="Coach only. List unprocessed Admin intake emails addressed to the signed-in Coach.",
        input_model=ListUnprocessedEmailsInput,
        handler=email_tools.tool_list_unprocessed_emails,
        is_mutating=False,
        access="read",
    ),
    "check_duplicate_cohort": ToolSpec(
        name="check_duplicate_cohort",
        description="Check if an email_id, cohort_code, or normalized cohort fingerprint already exists.",
        input_model=CheckDuplicateCohortInput,
        handler=email_tools.tool_check_duplicate_cohort,
        is_mutating=False,
        access="read",
    ),
    "record_sync_outcome": ToolSpec(
        name="record_sync_outcome",
        description="Coach only. Record an email sync processing outcome in chatbot.email_cohort_sync_log.",
        input_model=RecordSyncOutcomeInput,
        handler=email_tools.tool_record_sync_outcome,
        is_mutating=True,
        access="write",
    ),
    "send_simulated_email": ToolSpec(
        name="send_simulated_email",
        description="Admin only. Send a simulated cohort request email to a Coach inbox.",
        input_model=SendSimulatedEmailInput,
        handler=email_tools.tool_send_simulated_email,
        is_mutating=True,
        access="write",
    ),
    # Notifications & reporting tools
    "get_unread_count": ToolSpec(
        name="get_unread_count",
        description="Get unread notification count for the signed-in user.",
        input_model=GetUnreadCountInput,
        handler=notification_report_tools.tool_get_unread_count,
        is_mutating=False,
        access="read",
    ),
    "list_notifications": ToolSpec(
        name="list_notifications",
        description="List notifications for the signed-in user (optionally unread only).",
        input_model=ListNotificationsInput,
        handler=notification_report_tools.tool_list_notifications,
        is_mutating=False,
        access="read",
    ),
    "mark_notifications_read": ToolSpec(
        name="mark_notifications_read",
        description="Mark specific notification IDs or all notifications as read for the signed-in user.",
        input_model=MarkNotificationsReadInput,
        handler=notification_report_tools.tool_mark_notifications_read,
        is_mutating=True,
        access="write",
    ),
    "create_notification": ToolSpec(
        name="create_notification",
        description="Admin only. Create a notification for a specific user.",
        input_model=CreateNotificationInput,
        handler=notification_report_tools.tool_create_notification,
        is_mutating=True,
        access="write",
    ),
    "delete_notification": ToolSpec(
        name="delete_notification",
        description="Admin only. Delete a notification by notification_id.",
        input_model=DeleteNotificationInput,
        handler=notification_report_tools.tool_delete_notification,
        is_mutating=True,
        access="write",
    ),
    "get_dashboard_summary": ToolSpec(
        name="get_dashboard_summary",
        description="Return live role-scoped cohort and trainer summary counts.",
        input_model=GetDashboardSummaryInput,
        handler=notification_report_tools.tool_get_dashboard_summary,
        is_mutating=False,
        access="read",
    ),
    "get_allocation_summary": ToolSpec(
        name="get_allocation_summary",
        description="Return live role-scoped allocation breakdown (automatic vs override, average score).",
        input_model=GetAllocationSummaryInput,
        handler=notification_report_tools.tool_get_allocation_summary,
        is_mutating=False,
        access="read",
    ),
    "list_audit_logs": ToolSpec(
        name="list_audit_logs",
        description="Admin only. Read paginated audit log entries filtered by actor, tool, or date.",
        input_model=ListAuditLogsInput,
        handler=notification_report_tools.tool_list_audit_logs,
        is_mutating=False,
        access="read",
    ),
    # Utility date tools
    "get_current_date": ToolSpec(
        name="get_current_date",
        description="Return the current UTC date (YYYY-MM-DD), weekday, and timestamp.",
        input_model=GetCurrentDateInput,
        handler=utility_tools.tool_get_current_date,
        is_mutating=False,
        access="read",
    ),
    "calculate_date": ToolSpec(
        name="calculate_date",
        description="Compute an exact calendar date by adding/subtracting days, months, or years from base_date.",
        input_model=CalculateDateInput,
        handler=utility_tools.tool_calculate_date,
        is_mutating=False,
        access="read",
    ),
    # Bulk engine tools (two-step select -> propose -> confirm -> chunked execution)
    "select_records": ToolSpec(
        name="select_records",
        description=(
            "Select trainer, cohort, or email records with server-side typed filters (e.g., has_active_cohort, "
            "workload_eq, skill_contains, available_on). Returns exact total_count, next_cursor, content_hash, "
            "snapshot_id/result_set_id, dual workload/open-cohort discrepancy info, data quality flags, "
            "and sample rows."
        ),
        input_model=SelectRecordsInput,
        handler=bulk_tools.tool_select_records,
        is_mutating=False,
        access="write",
    ),
    "propose_bulk_change": ToolSpec(
        name="propose_bulk_change",
        description=(
            "Create a single confirmation card for a bulk operation (soft_delete, hard_delete, restore, "
            "update_trainers, update_cohorts, change_cohort_status, assign_trainer, extend_dates, "
            "create_trainers, create_cohorts, email_sync) against a snapshot_id from select_records. "
            "Never writes until the user clicks Confirm on the card."
        ),
        input_model=ProposeBulkChangeInput,
        handler=bulk_tools.tool_propose_bulk_change,
        is_mutating=True,
        access="write",
    ),
    "list_coaches": ToolSpec(
        name="list_coaches",
        description=(
            "List every active Coach with user_id, name, email, and cohort_count. "
            "Admin MUST call this when creating a cohort without a specified Coach owner."
        ),
        input_model=ListCoachesInput,
        handler=user_tools.tool_list_coaches,
        is_mutating=False,
        access="read",
    ),
    "get_bulk_job_status": ToolSpec(
        name="get_bulk_job_status",
        description="Inspect progress and stored counts (processed/total/succeeded/failed/skipped) of a bulk job.",
        input_model=GetBulkJobStatusInput,
        handler=bulk_tools.tool_get_bulk_job_status,
        is_mutating=False,
        access="read",
    ),
    "stage_bulk_write": ToolSpec(
        name="stage_bulk_write",
        description=(
            "Stage a bulk create or update for 1 to 10,000 cohorts or trainers (Coach limit 1,000). "
            "Validates every row independently, stores staged hash, and creates one confirmation card."
        ),
        input_model=StageBulkWriteInput,
        handler=bulk_tools.tool_stage_bulk_write,
        is_mutating=True,
        access="write",
    ),
    "resolve_target": ToolSpec(
        name="resolve_target",
        description=(
            "Search trainer or cohort records by name, email, or code on the server. "
            "Returns candidates with exact_match flag and stores a result_set for pronoun resolution."
        ),
        input_model=ResolveTargetInput,
        handler=bulk_tools.tool_resolve_target,
        is_mutating=False,
        access="write",
    ),
    "read_back": ToolSpec(
        name="read_back",
        description=("Re-query committed stored values (or live bulk job progress) before stating a mutation result."),
        input_model=ReadBackInput,
        handler=bulk_tools.tool_read_back,
        is_mutating=False,
        access="read",
    ),
}

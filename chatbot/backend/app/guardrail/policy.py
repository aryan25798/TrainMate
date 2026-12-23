"""Deterministic RBAC permission matrix, unified permission map, and ownership rules (Section 6.2 & 6.4)."""

from __future__ import annotations

from dataclasses import dataclass

from app.auth.models import CallerContext, Role


class AuthorizationError(Exception):
    """Raised when deterministic RBAC rejects an action or resource access."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


# Single source of truth: every MCP tool maps to one canonical permission name.
TOOL_PERMISSIONS: dict[str, str] = {
    # Cohort tools
    "search_cohorts": "cohort:read",
    "get_cohort": "cohort:read",
    "create_cohort": "cohort:create",
    "update_cohort": "cohort:update",
    "update_cohorts": "cohort:bulk_update",
    "change_cohort_status": "cohort:change_status",
    "override_cohort_status": "cohort:override_status",
    "delete_cohort": "cohort:delete",
    "delete_cohorts": "cohort:bulk_delete",
    # Allocation tools
    "run_allocation": "allocation:run",
    "explain_allocation": "allocation:explain",
    "reallocate_cohort": "allocation:reallocate",
    "override_trainer": "allocation:override_trainer",
    # Trainer tools
    "search_trainers": "trainer:read",
    "list_trainers": "trainer:read",
    "get_trainer_capacity": "trainer:capacity",
    "check_trainer_eligibility": "trainer:eligibility",
    "create_trainer": "trainer:create",
    "update_trainers": "trainer:bulk_update",
    "delete_trainer": "trainer:delete",
    "restore_trainer": "trainer:restore",
    "set_trainer_availability": "trainer:availability",
    "restore_cohort": "cohort:restore",
    "resolve_target": "trainer:read",
    "read_back": "bulk:read",
    "stage_bulk_write": "bulk:propose",
    # User tools
    "list_users": "user:read",
    "list_coaches": "coach:read",
    "create_user": "user:create",
    "update_user": "user:update",
    "delete_user": "user:delete",
    "reset_user_password": "user:reset_password",
    # Email intake tools
    "list_unprocessed_emails": "email:list_unprocessed",
    "check_duplicate_cohort": "email:check_duplicate",
    "record_sync_outcome": "email:record_sync",
    "send_simulated_email": "email:send_simulated",
    # Notifications, audit & reporting
    "get_unread_count": "notification:read",
    "list_notifications": "notification:read",
    "mark_notifications_read": "notification:mark_read",
    "create_notification": "notification:create",
    "delete_notification": "notification:delete",
    "get_dashboard_summary": "report:dashboard",
    "get_allocation_summary": "report:allocation",
    "list_audit_logs": "audit:read",
    # Utility tools
    "get_current_date": "utility:date",
    "calculate_date": "utility:date",
    # Bulk engine tools
    "select_records": "bulk:select",
    "propose_bulk_change": "bulk:propose",
    "get_bulk_job_status": "bulk:read",
}

# Email inbox sync is strictly Coach-only per Section 6.2
COACH_ONLY_TOOLS: frozenset[str] = frozenset({"list_unprocessed_emails", "record_sync_outcome"})
_COACH_ONLY_PERMISSIONS: frozenset[str] = frozenset({"email:list_unprocessed", "email:record_sync", "email:sync"})

# All permissions derived from TOOL_PERMISSIONS plus REST-only permissions
ALL_PERMISSIONS: frozenset[str] = frozenset(TOOL_PERMISSIONS.values()) | frozenset(
    {"email:sync", "trainer:hard_delete"}
)

ROLE_PERMISSIONS: dict[Role, frozenset[str]] = {
    Role.ADMIN: ALL_PERMISSIONS - _COACH_ONLY_PERMISSIONS,
    Role.COACH: frozenset(
        {
            "cohort:read",
            "cohort:create",
            "cohort:update",
            "cohort:bulk_update",
            "cohort:change_status",
            "allocation:run",
            "allocation:explain",
            "allocation:reallocate",
            "trainer:read",
            "trainer:capacity",
            "trainer:eligibility",
            "email:list_unprocessed",
            "email:check_duplicate",
            "email:record_sync",
            "email:sync",
            "notification:read",
            "notification:mark_read",
            "report:dashboard",
            "report:allocation",
            "utility:date",
            "coach:read",
            "bulk:select",
            "bulk:propose",
            "bulk:read",
        }
    ),
    Role.TRAINER: frozenset(
        {
            "cohort:read",
            "allocation:explain",
            "trainer:read",
            "trainer:capacity",
            "notification:read",
            "notification:mark_read",
            "report:dashboard",
            "report:allocation",
            "utility:date",
            "coach:read",
        }
    ),
}

# Derived tool-to-role matrix (kept for compatibility and explicit inspection)
TOOL_ROLE_MATRIX: dict[str, frozenset[Role]] = {
    tool_name: frozenset(role for role, perms in ROLE_PERMISSIONS.items() if perm in perms)
    for tool_name, perm in TOOL_PERMISSIONS.items()
}


@dataclass(frozen=True, slots=True)
class PolicyDecision:
    allowed: bool
    reason: str


def get_permissions_for_role(role: Role) -> list[str]:
    """Return sorted canonical permission names granted to role."""
    return sorted(ROLE_PERMISSIONS.get(role, frozenset()))


def has_permission(caller: CallerContext, permission: str) -> bool:
    """Return True if caller's active verified role holds the given permission."""
    return permission in ROLE_PERMISSIONS.get(caller.role, frozenset())


def assert_permission(caller: CallerContext, permission: str) -> None:
    """Raise AuthorizationError if caller lacks the required permission."""
    if not has_permission(caller, permission):
        raise AuthorizationError(f"Role {caller.role.value} lacks permission '{permission}'")


def check_tool_role(caller: CallerContext, tool_name: str) -> PolicyDecision:
    """Verify caller's verified JWT role is permitted to invoke tool_name (single permission source)."""
    permission = TOOL_PERMISSIONS.get(tool_name)
    if permission is None:
        return PolicyDecision(False, f"Unknown or unregistered tool '{tool_name}'")
    if not has_permission(caller, permission):
        return PolicyDecision(
            False,
            f"Role {caller.role.value} lacks permission '{permission}' (required for '{tool_name}')",
        )
    if caller.role == Role.TRAINER and caller.trainer_id is None:
        return PolicyDecision(False, "Trainer profile is not linked to this user account")
    return PolicyDecision(True, "Allowed")


def check_bulk_permission(
    caller: CallerContext,
    entity: str,
    operation: str | None = None,
) -> PolicyDecision:
    """Single shared permission check for bulk selection and mutations across chat, REST, and admin console."""
    if caller.role == Role.ADMIN:
        return PolicyDecision(True, "Allowed")
    if operation == "hard_delete":
        perm = "trainer:hard_delete" if entity == "trainer" else "cohort:delete"
        return PolicyDecision(
            False,
            f"Role {caller.role.value} lacks permission '{perm}' (hard delete is restricted to Admin Console).",
        )
    if caller.role == Role.TRAINER:
        return PolicyDecision(
            False,
            f"Role {caller.role.value} lacks permission 'bulk:select' (Trainers cannot run bulk operations).",
        )
    if caller.role == Role.COACH:
        if entity == "trainer":
            perm = "trainer:bulk_update" if operation else "trainer:bulk_read"
            return PolicyDecision(
                False,
                f"Role COACH lacks permission '{perm}' (Coaches have no bulk write or deletion access to trainers).",
            )
        if operation == "create_trainers":
            return PolicyDecision(
                False,
                "Role COACH lacks permission 'trainer:create' (only Administrators can create trainers).",
            )
    if operation == "restore":
        perm = "trainer:restore" if entity == "trainer" else "cohort:restore"
        if not has_permission(caller, perm):
            return PolicyDecision(False, f"Role {caller.role.value} lacks permission '{perm}'.")
    if not has_permission(caller, "bulk:select"):
        return PolicyDecision(False, f"Role {caller.role.value} lacks permission 'bulk:select'.")
    return PolicyDecision(True, "Allowed")


def assert_cohort_read_access(
    caller: CallerContext,
    coach_user_id: int | None,
    assigned_trainer_id: int | None,
) -> None:
    """Enforce cohort read ownership."""
    if caller.role == Role.ADMIN:
        return
    if caller.role == Role.COACH and coach_user_id is not None and coach_user_id == caller.user_id:
        return
    if caller.role == Role.TRAINER and caller.trainer_id is not None and assigned_trainer_id == caller.trainer_id:
        return
    raise AuthorizationError("You do not have permission to view this cohort")


def assert_cohort_write_access(caller: CallerContext, coach_user_id: int | None) -> None:
    """Enforce cohort write ownership (ADMIN all, COACH own only, TRAINER never)."""
    if caller.role == Role.ADMIN:
        return
    if caller.role == Role.COACH and coach_user_id is not None and coach_user_id == caller.user_id:
        return
    raise AuthorizationError("You do not have permission to modify this cohort")


def assert_trainer_read_access(
    caller: CallerContext,
    trainer_id: int,
    coach_relevant_trainer_ids: set[int] | None = None,
) -> None:
    """Enforce trainer read scope (Section 6.2)."""
    if caller.role == Role.ADMIN:
        return
    if caller.role == Role.TRAINER:
        if caller.trainer_id != trainer_id:
            raise AuthorizationError("Trainers may only view their own trainer record")
        return
    if (
        caller.role == Role.COACH
        and coach_relevant_trainer_ids is not None
        and trainer_id not in coach_relevant_trainer_ids
    ):
        raise AuthorizationError("Coaches may only inspect trainers relevant to their own cohorts")

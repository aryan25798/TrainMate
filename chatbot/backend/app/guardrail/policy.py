"""Deterministic RBAC permission matrix and ownership rules (Section 6.2)."""

from __future__ import annotations

from dataclasses import dataclass

from app.auth.models import CallerContext, Role


class AuthorizationError(Exception):
    """Raised when deterministic RBAC rejects an action or resource access."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


# Tool-level role allowlist matching Section 6.2 exactly
TOOL_ROLE_MATRIX: dict[str, frozenset[Role]] = {
    # Cohort tools
    "search_cohorts": frozenset({Role.ADMIN, Role.COACH, Role.TRAINER}),
    "get_cohort": frozenset({Role.ADMIN, Role.COACH, Role.TRAINER}),
    "create_cohort": frozenset({Role.ADMIN, Role.COACH}),
    "update_cohort": frozenset({Role.ADMIN, Role.COACH}),
    "change_cohort_status": frozenset({Role.ADMIN, Role.COACH}),
    "delete_cohort": frozenset({Role.ADMIN}),
    # Allocation tools
    "run_allocation": frozenset({Role.ADMIN, Role.COACH}),
    "explain_allocation": frozenset({Role.ADMIN, Role.COACH, Role.TRAINER}),
    "reallocate_cohort": frozenset({Role.ADMIN, Role.COACH}),
    "override_trainer": frozenset({Role.ADMIN}),
    # Trainer tools
    "search_trainers": frozenset({Role.ADMIN, Role.COACH, Role.TRAINER}),
    "get_trainer_capacity": frozenset({Role.ADMIN, Role.COACH, Role.TRAINER}),
    "check_trainer_eligibility": frozenset({Role.ADMIN, Role.COACH}),
    "set_trainer_availability": frozenset({Role.ADMIN}),
    # Email intake tools
    "list_unprocessed_emails": frozenset({Role.COACH}),
    "check_duplicate_cohort": frozenset({Role.COACH, Role.ADMIN}),
    "record_sync_outcome": frozenset({Role.COACH}),
    "send_simulated_email": frozenset({Role.ADMIN}),
    # Notifications and reports
    "get_unread_count": frozenset({Role.ADMIN, Role.COACH, Role.TRAINER}),
    "list_notifications": frozenset({Role.ADMIN, Role.COACH, Role.TRAINER}),
    "mark_notifications_read": frozenset({Role.ADMIN, Role.COACH, Role.TRAINER}),
    "get_dashboard_summary": frozenset({Role.ADMIN, Role.COACH, Role.TRAINER}),
    "get_allocation_summary": frozenset({Role.ADMIN, Role.COACH, Role.TRAINER}),
}


@dataclass(frozen=True, slots=True)
class PolicyDecision:
    allowed: bool
    reason: str


def check_tool_role(caller: CallerContext, tool_name: str) -> PolicyDecision:
    """Verify caller's verified JWT role is permitted to invoke tool_name."""
    allowed_roles = TOOL_ROLE_MATRIX.get(tool_name)
    if allowed_roles is None:
        return PolicyDecision(False, f"Unknown or unregistered tool '{tool_name}'")
    if caller.role not in allowed_roles:
        return PolicyDecision(
            False,
            f"Role {caller.role.value} is not authorized to perform '{tool_name}'",
        )
    if caller.role == Role.TRAINER and caller.trainer_id is None:
        return PolicyDecision(False, "Trainer profile is not linked to this user account")
    return PolicyDecision(True, "Allowed")


def assert_cohort_read_access(
    caller: CallerContext,
    coach_user_id: int,
    assigned_trainer_id: int | None,
) -> None:
    """Enforce cohort read ownership."""
    if caller.role == Role.ADMIN:
        return
    if caller.role == Role.COACH and coach_user_id == caller.user_id:
        return
    if caller.role == Role.TRAINER and caller.trainer_id is not None and assigned_trainer_id == caller.trainer_id:
        return
    raise AuthorizationError("You do not have permission to view this cohort")


def assert_cohort_write_access(caller: CallerContext, coach_user_id: int) -> None:
    """Enforce cohort write ownership (ADMIN all, COACH own only, TRAINER never)."""
    if caller.role == Role.ADMIN:
        return
    if caller.role == Role.COACH and coach_user_id == caller.user_id:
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

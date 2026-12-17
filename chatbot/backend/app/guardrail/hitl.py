"""Deterministic Human-in-the-Loop (HITL) classification and proposal builder."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class HITLProposal:
    action_name: str
    tool_name: str
    tool_args: dict[str, Any]
    target_ids: list[str]
    consequence_summary: str


def requires_hitl(tool_name: str, args: dict[str, Any]) -> bool:
    """Return True if this tool invocation requires human confirmation before execution."""
    if tool_name in {"delete_cohort", "override_trainer", "set_trainer_availability"}:
        return True
    if tool_name == "change_cohort_status":
        status = str(args.get("status", "")).strip().upper()
        return status == "CANCELLED"
    return False


def build_hitl_proposal(
    tool_name: str,
    args: dict[str, Any],
    context_details: dict[str, Any] | None = None,
) -> HITLProposal:
    """Build deterministic HITL confirmation metadata summarizing exact targets and side effects."""
    info = context_details or {}
    if tool_name == "delete_cohort":
        cohort_id = args.get("cohort_id")
        code = info.get("cohort_code", f"#{cohort_id}")
        trainer_name = info.get("assigned_trainer_name")
        notif_count = int(info.get("notification_count", 0))
        parts = [f"Permanently delete cohort {code}."]
        if trainer_name:
            old_w = info.get("trainer_workload", "?")
            new_w = max(0, int(old_w) - 1) if isinstance(old_w, int) else "?"
            parts.append(f"Release trainer {trainer_name} (workload {old_w} -> {new_w}).")
        if notif_count:
            parts.append(f"Remove {notif_count} linked notification(s).")
        return HITLProposal(
            action_name="Delete Cohort",
            tool_name=tool_name,
            tool_args=dict(args),
            target_ids=[f"cohort:{cohort_id}"],
            consequence_summary=" ".join(parts),
        )

    if tool_name == "change_cohort_status":
        cohort_id = args.get("cohort_id")
        code = info.get("cohort_code", f"#{cohort_id}")
        trainer_name = info.get("assigned_trainer_name")
        parts = [f"Cancel cohort {code} (status -> CANCELLED)."]
        if trainer_name:
            old_w = info.get("trainer_workload", "?")
            new_w = max(0, int(old_w) - 1) if isinstance(old_w, int) else "?"
            parts.append(f"Unassign trainer {trainer_name} and reduce workload ({old_w} -> {new_w}).")
        return HITLProposal(
            action_name="Cancel Cohort",
            tool_name=tool_name,
            tool_args=dict(args),
            target_ids=[f"cohort:{cohort_id}"],
            consequence_summary=" ".join(parts),
        )

    if tool_name == "override_trainer":
        cohort_id = args.get("cohort_id")
        new_trainer_id = args.get("new_trainer_id")
        code = info.get("cohort_code", f"#{cohort_id}")
        old_name = info.get("old_trainer_name")
        new_name = info.get("new_trainer_name", f"Trainer #{new_trainer_id}")
        reason = str(args.get("reason", "")).strip()
        parts = [f"Override trainer on cohort {code} to {new_name} (ADMIN_OVERRIDE)."]
        if old_name:
            parts.append(f"Previous trainer {old_name} workload decrements by 1; {new_name} increments by 1.")
        else:
            parts.append(f"Trainer {new_name} workload increments by 1.")
        if reason:
            parts.append(f"Reason: {reason}.")
        parts.append("Notifications will be sent to affected trainers and the coach.")
        return HITLProposal(
            action_name="Override Trainer",
            tool_name=tool_name,
            tool_args=dict(args),
            target_ids=[f"cohort:{cohort_id}", f"trainer:{new_trainer_id}"],
            consequence_summary=" ".join(parts),
        )

    if tool_name == "set_trainer_availability":
        trainer_id = args.get("trainer_id")
        trainer_name = info.get("trainer_name", f"Trainer #{trainer_id}")
        available = args.get("available")
        av_from = args.get("available_from")
        av_till = args.get("available_till")
        summary = (
            f"Update availability for {trainer_name}: "
            f"available={available}, window={av_from or 'auto'} to {av_till or 'auto'}."
        )
        return HITLProposal(
            action_name="Update Trainer Availability",
            tool_name=tool_name,
            tool_args=dict(args),
            target_ids=[f"trainer:{trainer_id}"],
            consequence_summary=summary,
        )

    raise ValueError(f"Tool '{tool_name}' does not require HITL")

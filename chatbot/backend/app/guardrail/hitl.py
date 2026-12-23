"""Deterministic Human-in-the-Loop (HITL) classification and proposal builder."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class HITLProposal:
    action_name: str
    tool_name: str
    tool_args: dict[str, Any]
    target_ids: list[str]
    consequence_summary: str
    warnings: list[str] = field(default_factory=list)
    preview_rows: list[dict[str, str]] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


def requires_hitl(tool_name: str, args: dict[str, Any], current_state: dict[str, Any] | None = None) -> bool:
    """Return True if this tool invocation requires human confirmation before execution."""
    if tool_name in {
        "delete_cohort",
        "delete_cohorts",
        "delete_trainer",
        "restore_trainer",
        "restore_cohort",
        "delete_user",
        "override_trainer",
        "set_trainer_availability",
        "update_trainers",
        "update_cohorts",
        "propose_bulk_change",
        "stage_bulk_write",
    }:
        return True
    if tool_name == "change_cohort_status":
        status = str(args.get("status", "")).strip().upper()
        return status == "CANCELLED"
    if tool_name == "override_cohort_status":
        target = str(args.get("status", "")).strip().upper()
        cur = current_state or {}
        old_status = str(cur.get("status", "")).strip().upper()
        has_trainer = cur.get("assigned_trainer_id") is not None
        releases_trainer = has_trainer and target in {"UNASSIGNED", "PENDING", "PROCESSING", "CANCELLED"}
        reopens = old_status in {"CANCELLED", "COMPLETED"} and target not in {"CANCELLED", "COMPLETED"}
        return target == "CANCELLED" or releases_trainer or reopens
    if tool_name == "update_user":
        return args.get("role") is not None
    return False


def build_hitl_proposal(
    tool_name: str,
    args: dict[str, Any],
    context_details: dict[str, Any] | None = None,
) -> HITLProposal:
    """Build deterministic HITL confirmation metadata summarizing exact targets, warnings, and side effects."""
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

    if tool_name == "delete_cohorts":
        cids = list(args.get("cohort_ids") or [])
        codes = info.get("cohort_codes") or [f"#{c}" for c in cids]
        notif_total = int(info.get("notification_count", 0))
        released = info.get("released_trainers") or []
        parts = [f"Permanently delete {len(cids)} cohort(s): {', '.join(str(x) for x in codes)}."]
        if released:
            parts.append(f"Release trainer(s): {', '.join(str(x) for x in released)}.")
        if notif_total:
            parts.append(f"Remove {notif_total} linked notification(s).")
        return HITLProposal(
            action_name="Bulk Delete Cohorts",
            tool_name=tool_name,
            tool_args=dict(args),
            target_ids=[f"cohort:{c}" for c in cids],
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

    if tool_name == "override_cohort_status":
        cohort_id = args.get("cohort_id")
        code = info.get("cohort_code", f"#{cohort_id}")
        old_status = info.get("old_status", "UNKNOWN")
        new_status = args.get("status", "")
        reason = str(args.get("reason", "")).strip()
        trainer_name = info.get("assigned_trainer_name")
        parts = [f"Override cohort {code} status from {old_status} to {new_status}."]
        if trainer_name and new_status in {"UNASSIGNED", "PENDING", "PROCESSING", "CANCELLED"}:
            parts.append(f"Release trainer {trainer_name} (workload -1).")
        if reason:
            parts.append(f"Reason: {reason}.")
        return HITLProposal(
            action_name="Override Cohort Status",
            tool_name=tool_name,
            tool_args=dict(args),
            target_ids=[f"cohort:{cohort_id}"],
            consequence_summary=" ".join(parts),
            preview_rows=[
                {
                    "target": str(code),
                    "field": "status",
                    "old_value": str(old_status),
                    "new_value": str(new_status),
                }
            ],
        )

    if tool_name == "override_trainer":
        cohort_id = args.get("cohort_id")
        new_trainer_id = args.get("new_trainer_id")
        code = info.get("cohort_code", f"#{cohort_id}")
        old_name = info.get("old_trainer_name")
        new_name = info.get("new_trainer_name", f"Trainer #{new_trainer_id}")
        reason = str(args.get("reason", "")).strip()
        warnings = list(info.get("warnings") or [])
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
            warnings=warnings,
        )

    if tool_name == "set_trainer_availability":
        trainer_id = args.get("trainer_id")
        trainer_name = info.get("trainer_name", f"Trainer #{trainer_id}")
        available = args.get("available")
        old_from = str(info.get("old_available_from", "—"))
        old_till = str(info.get("old_available_till", "—"))
        new_from = str(args.get("available_from") or old_from)
        new_till = str(args.get("available_till") or old_till)
        summary = (
            f"Update availability for {trainer_name} (available={available}): "
            f"{old_from} -> {new_from} through {old_till} -> {new_till}."
        )
        return HITLProposal(
            action_name="Update Trainer Availability",
            tool_name=tool_name,
            tool_args=dict(args),
            target_ids=[f"trainer:{trainer_id}"],
            consequence_summary=summary,
            preview_rows=[
                {"target": str(trainer_name), "field": "available_from", "old_value": old_from, "new_value": new_from},
                {"target": str(trainer_name), "field": "available_till", "old_value": old_till, "new_value": new_till},
            ],
        )

    if tool_name == "update_trainers":
        preview_rows = list(info.get("preview_rows") or [])
        updates = list(args.get("updates") or [])
        target_ids = [f"trainer:{u.get('trainer_id')}" for u in updates]
        names = info.get("trainer_names") or target_ids
        summary = f"Update {len(updates)} trainer record(s): {', '.join(str(n) for n in names)}."
        return HITLProposal(
            action_name="Bulk Update Trainers",
            tool_name=tool_name,
            tool_args=dict(args),
            target_ids=target_ids,
            consequence_summary=summary,
            preview_rows=preview_rows,
        )

    if tool_name == "update_cohorts":
        preview_rows = list(info.get("preview_rows") or [])
        updates = list(args.get("updates") or [])
        target_ids = [f"cohort:{u.get('cohort_id')}" for u in updates]
        codes = info.get("cohort_codes") or target_ids
        summary = f"Update {len(updates)} cohort record(s): {', '.join(str(c) for c in codes)}."
        return HITLProposal(
            action_name="Bulk Update Cohorts",
            tool_name=tool_name,
            tool_args=dict(args),
            target_ids=target_ids,
            consequence_summary=summary,
            preview_rows=preview_rows,
        )

    if tool_name == "delete_trainer":
        trainer_id = args.get("trainer_id")
        name = info.get("trainer_name", f"Trainer #{trainer_id}")
        affected = list(info.get("affected_cohorts") or [])
        linked_user = info.get("linked_user")
        parts = [f"Soft-delete trainer {name} (#{trainer_id}, restorable)."]
        if affected:
            parts.append(f"Blocked while assigned to {len(affected)} open cohort(s) ({', '.join(affected)}).")
        if linked_user:
            parts.append(
                f"Linked login account: {linked_user.get('email')} (unchanged unless you opt in on this card)."
            )
        meta: dict[str, Any] = {
            "matched_name": str(name),
            "staged_operation": "soft_delete",
        }
        if args.get("requested_name"):
            meta["requested_name"] = str(args["requested_name"])
        if info.get("requires_second_click"):
            meta["requires_second_click"] = True
        if linked_user:
            meta["linked_user"] = linked_user
        return HITLProposal(
            action_name="Soft Delete Trainer",
            tool_name=tool_name,
            tool_args=dict(args),
            target_ids=[f"trainer:{trainer_id}"],
            consequence_summary=" ".join(parts),
            warnings=list(info.get("warnings") or []),
            preview_rows=[
                {
                    "target": f"{name} (#{trainer_id})",
                    "field": "deleted_at",
                    "old_value": "active",
                    "new_value": "BLOCKED — has open cohorts" if affected else "soft-deleted (restorable)",
                }
            ],
            metadata=meta,
        )

    if tool_name == "restore_trainer":
        trainer_id = args.get("trainer_id")
        name = info.get("trainer_name", f"Trainer #{trainer_id}")
        return HITLProposal(
            action_name="Restore Trainer",
            tool_name=tool_name,
            tool_args=dict(args),
            target_ids=[f"trainer:{trainer_id}"],
            consequence_summary=f"Restore soft-deleted trainer {name} (#{trainer_id}) back to active status.",
            preview_rows=[
                {
                    "target": f"{name} (#{trainer_id})",
                    "field": "deleted_at",
                    "old_value": "soft-deleted",
                    "new_value": "active",
                }
            ],
            metadata={"staged_operation": "restore"},
        )

    if tool_name == "restore_cohort":
        cohort_id = args.get("cohort_id")
        code = info.get("cohort_code", f"#{cohort_id}")
        return HITLProposal(
            action_name="Restore Cohort",
            tool_name=tool_name,
            tool_args=dict(args),
            target_ids=[f"cohort:{cohort_id}"],
            consequence_summary=f"Restore soft-deleted cohort {code} (#{cohort_id}) back to active status.",
            preview_rows=[
                {
                    "target": f"{code} (#{cohort_id})",
                    "field": "deleted_at",
                    "old_value": "soft-deleted",
                    "new_value": "active",
                }
            ],
            metadata={"staged_operation": "restore"},
        )

    if tool_name in {"propose_bulk_change", "stage_bulk_write"}:
        return HITLProposal(
            action_name=str(info.get("action_name") or f"Bulk {args.get('operation', 'Change')}"),
            tool_name=tool_name,
            tool_args=dict(args),
            target_ids=list(info.get("target_ids") or []),
            consequence_summary=str(info.get("consequence_summary") or "Execute bulk operation."),
            warnings=list(info.get("warnings") or []),
            preview_rows=list(info.get("preview_rows") or []),
            metadata=dict(info.get("metadata") or {}),
        )

    if tool_name == "delete_user":
        uid = args.get("user_id")
        email = info.get("email", f"User #{uid}")
        linked_trainer = info.get("linked_trainer")
        blocking = list(info.get("blocking_cohorts") or [])
        parts = [f"Soft-delete user account {email} (restorable)."]
        if linked_trainer:
            parts.append(
                f"Linked trainer profile #{linked_trainer.get('trainer_id')} "
                "(unchanged unless you opt in on this card)."
            )
        if blocking:
            parts.append(f"Blocked by {len(blocking)} owned cohort(s); reassign them first.")
        meta_u: dict[str, Any] = {"staged_operation": "soft_delete_user"}
        if linked_trainer:
            meta_u["linked_trainer"] = linked_trainer
        return HITLProposal(
            action_name="Soft Delete User",
            tool_name=tool_name,
            tool_args=dict(args),
            target_ids=[f"user:{uid}"],
            consequence_summary=" ".join(parts),
            warnings=list(info.get("warnings") or []),
            metadata=meta_u,
        )

    if tool_name == "update_user":
        uid = args.get("user_id")
        email = info.get("email", f"User #{uid}")
        old_role = str(info.get("old_role", "UNKNOWN"))
        new_role = str(args.get("role", old_role))
        return HITLProposal(
            action_name="Change User Role",
            tool_name=tool_name,
            tool_args=dict(args),
            target_ids=[f"user:{uid}"],
            consequence_summary=f"Change role for {email} from {old_role} to {new_role}.",
            preview_rows=[{"target": str(email), "field": "role", "old_value": old_role, "new_value": new_role}],
        )

    raise ValueError(f"Tool '{tool_name}' does not require HITL")

"""Central transactional MCP tool executor with 3-layer RBAC, HITL gate, audit, and retries."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import ValidationError

from app.allocation.scorer import calculate_breakdown, evaluate_trainer
from app.auth.models import CallerContext
from app.bulk.engine import BulkValidationError, build_bulk_proposal
from app.config import Settings
from app.db import audit_repo, cohort_repo, hitl_repo, notification_repo, snapshot_repo, trainer_repo, user_repo
from app.db.pool import DatabaseManager
from app.db.transactions import rls_transaction, run_with_transient_retry
from app.guardrail.hitl import build_hitl_proposal, requires_hitl
from app.guardrail.policy import AuthorizationError, assert_cohort_write_access, check_tool_role
from app.guardrail.target_guard import check_single_target_matches_context
from app.mcp_server.registry import TOOL_REGISTRY
from app.mcp_server.schemas import ToolErrorCode, ToolErrorModel, ToolExecutionResult
from app.mcp_server.tx_helpers import row_to_cohort_input, row_to_trainer_input
from app.observability.logging import get_logger
from app.observability.metrics import (
    AUTH_DENIALS_TOTAL,
    BULK_CARD_BUILD_SECONDS,
    BULK_REQUESTS_TOTAL,
    TOOL_CALLS_TOTAL,
    WRONG_TARGET_BLOCKED_TOTAL,
)
from app.observability.tracing import traced_span

logger = get_logger(__name__)


class ToolExecutor:
    """Executes MCP tools with deterministic RBAC, HITL pause, RLS, retries, and audit logging."""

    def __init__(self, db: DatabaseManager, settings: Settings) -> None:
        self._db = db
        self._settings = settings

    async def execute(
        self,
        *,
        caller: CallerContext,
        tool_name: str,
        raw_args: dict[str, Any],
        thread_id: str | None = None,
        idempotency_key: str | None = None,
        request_id: str | None = None,
        hitl_approved: bool = False,
    ) -> ToolExecutionResult:
        # 1. Registry lookup & role check (Layer 2 RBAC)
        spec = TOOL_REGISTRY.get(tool_name)
        if spec is None:
            AUTH_DENIALS_TOTAL.labels(layer="tool_registry").inc()
            return ToolExecutionResult(
                ok=False,
                tool_name=tool_name,
                error=ToolErrorModel(code=ToolErrorCode.VALIDATION_ERROR, message=f"Unknown tool '{tool_name}'"),
            )

        decision = check_tool_role(caller, tool_name)
        if not decision.allowed:
            AUTH_DENIALS_TOTAL.labels(layer="tool_rbac").inc()
            await self._record_audit_safe(
                caller=caller,
                action_type="TOOL_DENIED",
                tool_name=tool_name,
                args=raw_args,
                result_status="FORBIDDEN",
                result_summary={"reason": decision.reason},
                thread_id=thread_id,
                idempotency_key=idempotency_key,
                request_id=request_id,
            )
            TOOL_CALLS_TOTAL.labels(tool=tool_name, status="forbidden").inc()
            return ToolExecutionResult(
                ok=False,
                tool_name=tool_name,
                error=ToolErrorModel(code=ToolErrorCode.FORBIDDEN, message=decision.reason),
            )

        # 2. Strict Pydantic validation (rejects extra caller spoofing args)
        if tool_name in {"select_records", "resolve_target"} and not raw_args.get("thread_id") and thread_id:
            raw_args = {**raw_args, "thread_id": thread_id}
        try:
            validated = spec.input_model.model_validate(raw_args)
        except ValidationError as exc:
            TOOL_CALLS_TOTAL.labels(tool=tool_name, status="validation_error").inc()
            return ToolExecutionResult(
                ok=False,
                tool_name=tool_name,
                error=ToolErrorModel(
                    code=ToolErrorCode.VALIDATION_ERROR,
                    message="Invalid tool arguments",
                    details={"errors": [{"loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()[:5]]},
                ),
            )

        validated_dict = validated.model_dump(mode="json")

        # 3. HITL confirmation gate (unless explicitly resumed by verified /api/agent/confirm)
        if not hitl_approved and (tool_name == "override_cohort_status" or requires_hitl(tool_name, validated_dict)):
            if tool_name == "override_cohort_status":
                # Check live cohort state to decide if status override releases a trainer, cancels, or reopens
                assert self._db.app_pool is not None
                async with rls_transaction(
                    self._db.app_pool,
                    caller,
                    set_chatbot_role=self._settings.db_set_chatbot_role,
                    access="read",
                ) as conn:
                    cur_cohort = await cohort_repo.get_cohort_by_id(conn, int(validated_dict["cohort_id"]))
                if cur_cohort is not None and requires_hitl(tool_name, validated_dict, cur_cohort):
                    return await self._create_hitl_pause(
                        caller=caller,
                        tool_name=tool_name,
                        validated_dict=validated_dict,
                        thread_id=thread_id or "default",
                        idempotency_key=idempotency_key,
                        request_id=request_id,
                    )
            else:
                return await self._create_hitl_pause(
                    caller=caller,
                    tool_name=tool_name,
                    validated_dict=validated_dict,
                    thread_id=thread_id or "default",
                    idempotency_key=idempotency_key,
                    request_id=request_id,
                )

        # 4. Transactional execution with bounded transient retry, role-separated pool & RLS
        async def _run_tx() -> ToolExecutionResult:
            assert self._db.app_pool is not None
            async with rls_transaction(
                self._db.app_pool,
                caller,
                set_chatbot_role=self._settings.db_set_chatbot_role,
                access=spec.access,
            ) as conn:
                try:
                    res = await spec.handler(conn, caller, validated)
                except AuthorizationError as auth_exc:
                    AUTH_DENIALS_TOTAL.labels(layer="tool_ownership").inc()
                    res = ToolExecutionResult(
                        ok=False,
                        tool_name=tool_name,
                        error=ToolErrorModel(code=ToolErrorCode.FORBIDDEN, message=auth_exc.message),
                    )
                if spec.is_mutating:
                    await audit_repo.append_audit_log(
                        conn,
                        actor_user_id=caller.user_id,
                        actor_role=caller.role.value,
                        action_type="TOOL_MUTATION",
                        tool_name=tool_name,
                        args=validated_dict,
                        result_status="OK" if res.ok else (res.error.code.value if res.error else "ERROR"),
                        result_summary={"ok": res.ok, "error": res.error.message if res.error else None},
                        thread_id=thread_id,
                        idempotency_key=idempotency_key,
                        request_id=request_id,
                    )
                return res

        with traced_span(f"mcp.tool.{tool_name}", {"tool": tool_name, "role": caller.role.value}):
            try:
                result = await run_with_transient_retry(_run_tx)
            except Exception as exc:
                logger.exception("MCP tool execution failed", extra={"tool": tool_name})
                TOOL_CALLS_TOTAL.labels(tool=tool_name, status="error").inc()
                return ToolExecutionResult(
                    ok=False,
                    tool_name=tool_name,
                    error=ToolErrorModel(
                        code=ToolErrorCode.TRANSIENT,
                        message=f"Database error while executing '{tool_name}'",
                        details={"error_type": type(exc).__name__},
                    ),
                )

        TOOL_CALLS_TOTAL.labels(
            tool=tool_name,
            status="ok" if result.ok else (result.error.code.value if result.error else "error"),
        ).inc()
        return result

    async def _create_hitl_pause(
        self,
        *,
        caller: CallerContext,
        tool_name: str,
        validated_dict: dict[str, Any],
        thread_id: str,
        idempotency_key: str | None,
        request_id: str | None,
    ) -> ToolExecutionResult:
        assert self._db.app_pool is not None
        async with rls_transaction(
            self._db.app_pool,
            caller,
            set_chatbot_role=self._settings.db_set_chatbot_role,
            access="write",
        ) as conn:
            context_details: dict[str, Any] = {}
            if tool_name in {"delete_cohort", "change_cohort_status", "override_cohort_status"}:
                cohort_id = int(validated_dict["cohort_id"])
                cohort = await cohort_repo.get_cohort_by_id(conn, cohort_id)
                if cohort is None:
                    return ToolExecutionResult(
                        ok=False,
                        tool_name=tool_name,
                        error=ToolErrorModel(code=ToolErrorCode.NOT_FOUND, message=f"Cohort #{cohort_id} not found"),
                    )
                try:
                    assert_cohort_write_access(caller, int(cohort["coach_user_id"]))
                except AuthorizationError as exc:
                    return ToolExecutionResult(
                        ok=False,
                        tool_name=tool_name,
                        error=ToolErrorModel(code=ToolErrorCode.FORBIDDEN, message=exc.message),
                    )
                notif_count = await notification_repo.count_notifications_for_cohort(conn, cohort_id)
                context_details = {
                    "cohort_code": cohort["cohort_code"],
                    "old_status": cohort.get("status"),
                    "assigned_trainer_name": cohort.get("assigned_trainer_name"),
                    "trainer_workload": cohort.get("trainer_current_workload"),
                    "notification_count": notif_count,
                }
            elif tool_name == "delete_cohorts":
                cids = [int(c) for c in validated_dict.get("cohort_ids", [])]
                codes: list[str] = []
                released: list[str] = []
                notif_total = 0
                for cid in cids:
                    ch = await cohort_repo.get_cohort_by_id(conn, cid)
                    if ch is None:
                        return ToolExecutionResult(
                            ok=False,
                            tool_name=tool_name,
                            error=ToolErrorModel(code=ToolErrorCode.NOT_FOUND, message=f"Cohort #{cid} not found"),
                        )
                    codes.append(str(ch["cohort_code"]))
                    if ch.get("assigned_trainer_name"):
                        released.append(str(ch["assigned_trainer_name"]))
                    notif_total += await notification_repo.count_notifications_for_cohort(conn, cid)
                context_details = {
                    "cohort_codes": codes,
                    "released_trainers": sorted(set(released)),
                    "notification_count": notif_total,
                }
            elif tool_name == "override_trainer":
                cohort_id = int(validated_dict["cohort_id"])
                new_tid = int(validated_dict["new_trainer_id"])
                cohort = await cohort_repo.get_cohort_by_id(conn, cohort_id)
                new_t = await trainer_repo.get_trainer_by_id(conn, new_tid)
                if cohort is None:
                    return ToolExecutionResult(
                        ok=False,
                        tool_name=tool_name,
                        error=ToolErrorModel(code=ToolErrorCode.NOT_FOUND, message=f"Cohort #{cohort_id} not found"),
                    )
                if new_t is None:
                    return ToolExecutionResult(
                        ok=False,
                        tool_name=tool_name,
                        error=ToolErrorModel(code=ToolErrorCode.NOT_FOUND, message=f"Trainer #{new_tid} not found"),
                    )
                cohort_input = row_to_cohort_input(cohort)
                prev_cnt = await cohort_repo.count_completed_cohorts_before(conn, new_tid, cohort_input.start_date)
                ev = evaluate_trainer(row_to_trainer_input(new_t), cohort_input, prev_cnt)
                bd = ev.breakdown or calculate_breakdown(row_to_trainer_input(new_t), cohort_input, prev_cnt)
                warnings: list[str] = []
                if not ev.eligible:
                    if bd.skill_score == 0:
                        warnings.append("No required skill matches")
                    if bd.availability_score == 0:
                        warnings.append(
                            f"Availability ({new_t['available_from']} to {new_t['available_till']}) "
                            f"does not cover cohort dates ({cohort['start_date']} to {cohort['end_date']})"
                        )
                    if int(new_t["current_workload"]) >= int(new_t["max_workload"]):
                        warnings.append(
                            f"Workload at capacity ({new_t['current_workload']} of {new_t['max_workload']})"
                        )
                context_details = {
                    "cohort_code": cohort["cohort_code"],
                    "old_trainer_name": cohort.get("assigned_trainer_name"),
                    "new_trainer_name": new_t["name"],
                    "warnings": warnings,
                }
            elif tool_name == "set_trainer_availability":
                tid = int(validated_dict["trainer_id"])
                trainer = await trainer_repo.get_trainer_by_id(conn, tid)
                if trainer is None:
                    return ToolExecutionResult(
                        ok=False,
                        tool_name=tool_name,
                        error=ToolErrorModel(code=ToolErrorCode.NOT_FOUND, message=f"Trainer #{tid} not found"),
                    )
                context_details = {
                    "trainer_name": trainer["name"],
                    "old_available_from": trainer.get("available_from"),
                    "old_available_till": trainer.get("available_till"),
                }
            elif tool_name == "update_trainers":
                preview_rows: list[dict[str, str]] = []
                trainer_names: list[str] = []
                for entry in validated_dict.get("updates", []):
                    tid = int(entry["trainer_id"])
                    tr = await trainer_repo.get_trainer_by_id(conn, tid)
                    if tr is None:
                        return ToolExecutionResult(
                            ok=False,
                            tool_name=tool_name,
                            error=ToolErrorModel(code=ToolErrorCode.NOT_FOUND, message=f"Trainer #{tid} not found"),
                        )
                    tname = str(tr["name"])
                    trainer_names.append(tname)
                    for field_key in (
                        "available_from",
                        "available_till",
                        "skill_set",
                        "experience_years",
                        "max_workload",
                        "name",
                        "email",
                    ):
                        if entry.get(field_key) is not None and str(entry[field_key]) != str(tr.get(field_key)):
                            preview_rows.append(
                                {
                                    "target": tname,
                                    "field": field_key,
                                    "old_value": str(tr.get(field_key, "—")),
                                    "new_value": str(entry[field_key]),
                                }
                            )
                context_details = {"trainer_names": trainer_names, "preview_rows": preview_rows}
            elif tool_name == "update_cohorts":
                preview_rows = []
                cohort_codes: list[str] = []
                for entry in validated_dict.get("updates", []):
                    cid = int(entry["cohort_id"])
                    ch = await cohort_repo.get_cohort_by_id(conn, cid)
                    if ch is None:
                        return ToolExecutionResult(
                            ok=False,
                            tool_name=tool_name,
                            error=ToolErrorModel(code=ToolErrorCode.NOT_FOUND, message=f"Cohort #{cid} not found"),
                        )
                    assert_cohort_write_access(caller, int(ch["coach_user_id"]))
                    ccode = str(ch["cohort_code"])
                    cohort_codes.append(ccode)
                    for field_key in (
                        "service_line",
                        "stream",
                        "required_skill",
                        "trainee_count",
                        "start_date",
                        "end_date",
                        "location",
                        "vertical",
                    ):
                        if entry.get(field_key) is not None and str(entry[field_key]) != str(ch.get(field_key)):
                            preview_rows.append(
                                {
                                    "target": ccode,
                                    "field": field_key,
                                    "old_value": str(ch.get(field_key, "—")),
                                    "new_value": str(entry[field_key]),
                                }
                            )
                context_details = {"cohort_codes": cohort_codes, "preview_rows": preview_rows}
            elif tool_name == "delete_trainer":
                tid = int(validated_dict["trainer_id"])
                tr = await trainer_repo.get_trainer_by_id(conn, tid)
                if tr is None:
                    return ToolExecutionResult(
                        ok=False,
                        tool_name=tool_name,
                        error=ToolErrorModel(code=ToolErrorCode.NOT_FOUND, message=f"Trainer #{tid} not found"),
                    )
                matched, mismatch_msg = await check_single_target_matches_context(
                    conn,
                    thread_id=thread_id,
                    user_id=caller.user_id,
                    entity="trainer",
                    proposed_id=tid,
                    proposed_name=str(tr["name"]),
                    requested_name=validated_dict.get("requested_name"),
                )
                if not matched:
                    WRONG_TARGET_BLOCKED_TOTAL.labels(entity="trainer").inc()
                    return ToolExecutionResult(
                        ok=False,
                        tool_name=tool_name,
                        error=ToolErrorModel(
                            code=ToolErrorCode.CONFLICT,
                            message=mismatch_msg or "Target mismatch with recent conversation referent",
                        ),
                    )
                cohorts = await cohort_repo.search_cohorts(conn, caller, limit=50, offset=0)
                affected = [str(c["cohort_code"]) for c in cohorts if c.get("assigned_trainer_id") == tid]
                linked_user = None
                if tr.get("user_id") is not None:
                    lu = await user_repo.get_user_by_id(conn, int(tr["user_id"]))
                    if lu is not None:
                        linked_user = {
                            "user_id": int(lu["user_id"]),
                            "name": str(lu["name"]),
                            "email": str(lu["email"]),
                            "role": str(lu["role"]),
                        }
                context_details = {
                    "trainer_name": tr["name"],
                    "affected_cohorts": affected,
                    "linked_user": linked_user,
                }
            elif tool_name == "restore_trainer":
                tid = int(validated_dict["trainer_id"])
                tr = await trainer_repo.get_trainer_by_id(conn, tid, include_deleted=True)
                if tr is None:
                    return ToolExecutionResult(
                        ok=False,
                        tool_name=tool_name,
                        error=ToolErrorModel(code=ToolErrorCode.NOT_FOUND, message=f"Trainer #{tid} not found"),
                    )
                context_details = {"trainer_name": tr["name"]}
            elif tool_name == "restore_cohort":
                cid = int(validated_dict["cohort_id"])
                ch = await cohort_repo.get_cohort_by_id(conn, cid, include_deleted=True)
                if ch is None:
                    return ToolExecutionResult(
                        ok=False,
                        tool_name=tool_name,
                        error=ToolErrorModel(code=ToolErrorCode.NOT_FOUND, message=f"Cohort #{cid} not found"),
                    )
                context_details = {"cohort_code": ch["cohort_code"]}
            elif tool_name in {"propose_bulk_change", "stage_bulk_write"}:
                t_card = time.perf_counter()
                bulk_args = dict(validated_dict)
                if tool_name == "stage_bulk_write":
                    op_map = {
                        ("create", "cohort"): "create_cohorts",
                        ("create", "trainer"): "create_trainers",
                        ("update", "cohort"): "update_cohorts",
                        ("update", "trainer"): "update_trainers",
                    }
                    bulk_args["operation"] = op_map[(str(bulk_args["operation"]), str(bulk_args["entity"]))]
                try:
                    bulk_info = await build_bulk_proposal(conn, caller, self._settings, bulk_args)
                except BulkValidationError as bexc:
                    BULK_REQUESTS_TOTAL.labels(
                        operation=str(bulk_args.get("operation", "unknown")),
                        status=bexc.code.lower(),
                    ).inc()
                    err_map = {
                        "FORBIDDEN": ToolErrorCode.FORBIDDEN,
                        "NOT_FOUND": ToolErrorCode.NOT_FOUND,
                        "CONFLICT": ToolErrorCode.CONFLICT,
                        "STALE_SNAPSHOT": ToolErrorCode.CONFLICT,
                    }
                    return ToolExecutionResult(
                        ok=False,
                        tool_name=tool_name,
                        error=ToolErrorModel(
                            code=err_map.get(bexc.code, ToolErrorCode.VALIDATION_ERROR),
                            message=bexc.message,
                            details=bexc.details,
                        ),
                    )
                BULK_CARD_BUILD_SECONDS.observe(time.perf_counter() - t_card)
                BULK_REQUESTS_TOTAL.labels(
                    operation=str(bulk_args.get("operation", "unknown")),
                    status="proposed",
                ).inc()
                context_details = bulk_info
            elif tool_name in {"delete_user", "update_user"}:
                uid = int(validated_dict["user_id"])
                u = await user_repo.get_user_by_id(conn, uid)
                if u is None:
                    return ToolExecutionResult(
                        ok=False,
                        tool_name=tool_name,
                        error=ToolErrorModel(code=ToolErrorCode.NOT_FOUND, message=f"User #{uid} not found"),
                    )
                context_details = {"email": u["email"], "old_role": u["role"]}
                if tool_name == "delete_user":
                    preview = await user_repo.get_user_delete_preview(conn, uid)
                    if preview:
                        context_details["linked_trainer"] = preview.get("soft_delete_trainer")
                        context_details["blocking_cohorts"] = preview.get("blocking_cohorts") or []

            proposal = build_hitl_proposal(tool_name, validated_dict, context_details)
            payload_hash = str(
                context_details.get("payload_hash") or snapshot_repo.compute_payload_hash(proposal.tool_args)
            )
            snapshot_id_val = str(context_details["snapshot_id"]) if context_details.get("snapshot_id") else None
            total_count_val = context_details.get("total_count")
            filter_summary_val = context_details.get("filter_summary")
            expires_at = datetime.now(UTC) + timedelta(seconds=self._settings.hitl_ttl_seconds)
            hitl_row = await hitl_repo.create_hitl_request(
                conn,
                thread_id=thread_id,
                user_id=caller.user_id,
                actor_role=caller.role.value,
                action_name=proposal.action_name,
                tool_name=proposal.tool_name,
                tool_args=proposal.tool_args,
                target_ids=proposal.target_ids,
                consequence_summary=proposal.consequence_summary,
                expires_at=expires_at,
                payload_hash=payload_hash,
                snapshot_id=snapshot_id_val,
                preview_rows=proposal.preview_rows,
                warnings=proposal.warnings,
                total_count=int(total_count_val) if total_count_val is not None else None,
                filter_summary=str(filter_summary_val) if filter_summary_val is not None else None,
                metadata=proposal.metadata,
            )
            await hitl_repo.supersede_pending_hitls(
                conn,
                thread_id=thread_id,
                user_id=caller.user_id,
                exclude_hitl_id=str(hitl_row["hitl_id"]),
            )
            await audit_repo.append_audit_log(
                conn,
                actor_user_id=caller.user_id,
                actor_role=caller.role.value,
                action_type="HITL_PROPOSED",
                tool_name=tool_name,
                args=validated_dict,
                result_status="PENDING",
                result_summary={
                    "hitl_id": str(hitl_row["hitl_id"]),
                    "payload_hash": payload_hash,
                    "snapshot_id": snapshot_id_val,
                    "total_count": total_count_val,
                    "consequence": proposal.consequence_summary,
                },
                thread_id=thread_id,
                idempotency_key=idempotency_key,
                request_id=request_id,
            )

        hitl_card_source: dict[str, Any] = {
            "thread_id": thread_id,
            "action_name": proposal.action_name,
            "tool_name": proposal.tool_name,
            "tool_args": proposal.tool_args,
            "target_ids": proposal.target_ids,
            "consequence_summary": proposal.consequence_summary,
            "warnings": proposal.warnings,
            "preview_rows": proposal.preview_rows,
            "status": "PENDING",
            "expires_at": expires_at,
            "payload_hash": payload_hash,
            "snapshot_id": snapshot_id_val,
            "total_count": int(total_count_val) if total_count_val is not None else None,
            "filter_summary": str(filter_summary_val) if filter_summary_val is not None else None,
            **hitl_row,
        }
        hitl_payload = hitl_repo.serialize_hitl_card(hitl_card_source)
        if context_details.get("blocked_count") is not None:
            hitl_payload["blocked_count"] = context_details["blocked_count"]
        if context_details.get("batch_info"):
            hitl_payload["batch_info"] = context_details["batch_info"]
        return ToolExecutionResult(
            ok=False,
            tool_name=tool_name,
            data={"hitl_request": hitl_payload},
            error=ToolErrorModel(
                code=ToolErrorCode.CONFIRMATION_REQUIRED,
                message=f"Confirmation required: {proposal.consequence_summary}",
                details={"hitl_request": hitl_payload},
            ),
            cards=[{"type": "hitl_confirmation", "hitl": hitl_payload}],
        )

    async def _record_audit_safe(
        self,
        *,
        caller: CallerContext,
        action_type: str,
        tool_name: str,
        args: dict[str, Any],
        result_status: str,
        result_summary: dict[str, Any],
        thread_id: str | None,
        idempotency_key: str | None,
        request_id: str | None,
    ) -> None:
        if self._db.app_pool is None:
            return
        try:
            async with rls_transaction(
                self._db.app_pool,
                caller,
                set_chatbot_role=self._settings.db_set_chatbot_role,
            ) as conn:
                await audit_repo.append_audit_log(
                    conn,
                    actor_user_id=caller.user_id,
                    actor_role=caller.role.value,
                    action_type=action_type,
                    tool_name=tool_name,
                    args=args,
                    result_status=result_status,
                    result_summary=result_summary,
                    thread_id=thread_id,
                    idempotency_key=idempotency_key,
                    request_id=request_id,
                )
        except Exception:
            logger.warning("Failed to persist audit record", extra={"tool": tool_name})

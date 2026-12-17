"""Central transactional MCP tool executor with 3-layer RBAC, HITL gate, audit, and retries."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import ValidationError

from app.auth.models import CallerContext
from app.config import Settings
from app.db import audit_repo, cohort_repo, hitl_repo, notification_repo, trainer_repo
from app.db.pool import DatabaseManager
from app.db.transactions import rls_transaction, run_with_transient_retry
from app.guardrail.hitl import build_hitl_proposal, requires_hitl
from app.guardrail.policy import AuthorizationError, assert_cohort_write_access, check_tool_role
from app.mcp_server.registry import TOOL_REGISTRY
from app.mcp_server.schemas import ToolErrorCode, ToolErrorModel, ToolExecutionResult
from app.observability.logging import get_logger
from app.observability.metrics import AUTH_DENIALS_TOTAL, TOOL_CALLS_TOTAL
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
        if not hitl_approved and requires_hitl(tool_name, validated_dict):
            return await self._create_hitl_pause(
                caller=caller,
                tool_name=tool_name,
                validated_dict=validated_dict,
                thread_id=thread_id or "default",
                idempotency_key=idempotency_key,
                request_id=request_id,
            )

        # 4. Transactional execution with bounded transient retry & RLS
        async def _run_tx() -> ToolExecutionResult:
            assert self._db.app_pool is not None
            async with rls_transaction(
                self._db.app_pool,
                caller,
                set_chatbot_role=self._settings.db_set_chatbot_role,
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
        ) as conn:
            context_details: dict[str, Any] = {}
            if tool_name in {"delete_cohort", "change_cohort_status"}:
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
                    "assigned_trainer_name": cohort.get("assigned_trainer_name"),
                    "trainer_workload": cohort.get("trainer_current_workload"),
                    "notification_count": notif_count,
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
                context_details = {
                    "cohort_code": cohort["cohort_code"],
                    "old_trainer_name": cohort.get("assigned_trainer_name"),
                    "new_trainer_name": new_t["name"],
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
                context_details = {"trainer_name": trainer["name"]}

            proposal = build_hitl_proposal(tool_name, validated_dict, context_details)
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
            )
            await audit_repo.append_audit_log(
                conn,
                actor_user_id=caller.user_id,
                actor_role=caller.role.value,
                action_type="HITL_PROPOSED",
                tool_name=tool_name,
                args=validated_dict,
                result_status="PENDING",
                result_summary={"hitl_id": str(hitl_row["hitl_id"]), "consequence": proposal.consequence_summary},
                thread_id=thread_id,
                idempotency_key=idempotency_key,
                request_id=request_id,
            )

        hitl_payload = {
            "hitl_id": str(hitl_row["hitl_id"]),
            "thread_id": thread_id,
            "action_name": proposal.action_name,
            "tool_name": proposal.tool_name,
            "target_ids": proposal.target_ids,
            "consequence_summary": proposal.consequence_summary,
            "status": "PENDING",
            "expires_at": expires_at.isoformat(),
            "destructive": tool_name in {"delete_cohort", "change_cohort_status"},
        }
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

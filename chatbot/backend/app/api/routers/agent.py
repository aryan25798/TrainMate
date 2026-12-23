"""Agent endpoints: chat (SSE + Idempotency), confirm (HITL), email-sync, and history."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from app.agents.email_sync_service import EmailSyncConflictError, EmailSyncService
from app.agents.graph import AgentOrchestrator, chunk_text_for_sse
from app.agents.run_manager import ActiveChatRun, ChatRunManager
from app.api.dependencies import get_current_caller, get_db_manager, require_roles
from app.api.errors import ApiError
from app.auth.models import CallerContext, Role
from app.bulk.engine import BulkJobEngine, BulkValidationError
from app.config import Settings, get_settings
from app.db import audit_repo, bulk_repo, conversation_repo, hitl_repo, idempotency_repo, snapshot_repo
from app.db.pool import DatabaseManager
from app.db.transactions import rls_transaction
from app.guardrail.output_guard import enforce_output_contract
from app.mcp_server.client import MCPToolClient
from app.mcp_server.schemas import ToolErrorCode, ToolErrorModel, ToolExecutionResult
from app.observability.logging import ctx_thread_id, get_logger
from app.observability.metrics import BULK_REQUESTS_TOTAL, HITL_DECISIONS_TOTAL
from app.observability.perf import RequestPerfTracker, ctx_perf

logger = get_logger(__name__)
router = APIRouter(prefix="/agent", tags=["agent"])
_SSE_HEADERS = {
    "Cache-Control": "no-cache, no-transform",
    "X-Accel-Buffering": "no",
}


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    thread_id: str | None = Field(default=None, min_length=1, max_length=128)
    message: str = Field(min_length=1, max_length=4000)
    edited_message_id: int | None = Field(default=None, gt=0)


class ConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hitl_id: str = Field(min_length=8, max_length=64)
    thread_id: str = Field(min_length=1, max_length=128)
    decision: Literal["APPROVE", "REJECT"]
    proceed_valid_only: bool = False
    confirmed_mismatch: bool = False
    apply_to_linked_record: bool = False


_TYPED_CONFIRM_WORDS = frozenset(
    {"confirm", "yes", "y", "ok", "okay", "approve", "approved", "proceed", "do it", "go ahead"}
)


_GREETING_ONLY = frozenset(
    {
        "hi",
        "hello",
        "hey",
        "hii",
        "hola",
        "namaste",
        "good morning",
        "good afternoon",
        "good evening",
        "yo",
        "sup",
        "thanks",
        "thank you",
        "ok",
        "okay",
    }
)


def _is_greeting_message(text: str) -> bool:
    return text.strip().lower().rstrip("!.?,") in _GREETING_ONLY


def _is_typed_confirmation(text: str) -> bool:
    return text.strip().lower().rstrip(".!") in _TYPED_CONFIRM_WORDS


def _format_sse(event_name: str, data: dict[str, Any]) -> str:
    return f"event: {event_name}\ndata: {json.dumps(data, default=str)}\n\n"


def _get_orchestrator(request: Request) -> AgentOrchestrator:
    orch: AgentOrchestrator | None = getattr(request.app.state, "orchestrator", None)
    if orch is None:
        raise ApiError(503, "agent_unavailable", "Agent orchestrator is not initialized")
    return orch


def _get_mcp_client(request: Request) -> MCPToolClient:
    client: MCPToolClient | None = getattr(request.app.state, "mcp_client", None)
    if client is None:
        raise ApiError(503, "mcp_unavailable", "MCP client is not initialized")
    return client


def _get_run_manager(request: Request) -> ChatRunManager:
    mgr: ChatRunManager | None = getattr(request.app.state, "run_manager", None)
    if mgr is None:
        mgr = ChatRunManager()
        request.app.state.run_manager = mgr
    return mgr


def _get_email_sync(request: Request) -> EmailSyncService:
    svc: EmailSyncService | None = getattr(request.app.state, "email_sync", None)
    if svc is None:
        raise ApiError(503, "email_sync_unavailable", "Email sync service is not initialized")
    return svc


@router.post("/chat")
async def chat_stream(
    payload: ChatRequest,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    after_seq_param: int = Query(default=0, ge=0, alias="after_seq"),
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
    db: DatabaseManager = Depends(get_db_manager),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> StreamingResponse:
    after_seq = after_seq_param
    if last_event_id and last_event_id.strip().isdigit():
        after_seq = max(after_seq, int(last_event_id.strip()))
    if not idempotency_key or not idempotency_key.strip():
        raise ApiError(400, "missing_idempotency_key", "Idempotency-Key header is required")
    if len(payload.message) > settings.max_chat_message_chars:
        raise ApiError(422, "message_too_long", f"Message exceeds {settings.max_chat_message_chars} characters")
    assert db.app_pool is not None

    req_id = getattr(request.state, "request_id", str(uuid.uuid4()))
    thread_id = (payload.thread_id or str(uuid.uuid4())).strip()
    ctx_thread_id.set(thread_id)
    idem_key = idempotency_key.strip()[:128]
    req_hash = idempotency_repo.compute_request_hash({"thread_id": payload.thread_id, "message": payload.message})
    run_manager = _get_run_manager(request)

    # Step A: If this request is already running or recently finished on this worker,
    # re-attach seamlessly (ChatGPT-style resumable streaming).
    existing_run = run_manager.get(caller.user_id, idem_key)
    if existing_run is not None:
        if existing_run.request_hash != req_hash:
            raise ApiError(
                409,
                "idempotency_conflict",
                "Idempotency-Key already used with a different request payload",
            )
        return StreamingResponse(
            existing_run.subscribe(after_seq=after_seq), media_type="text/event-stream", headers=_SSE_HEADERS
        )

    async with rls_transaction(db.app_pool, caller, set_chatbot_role=settings.db_set_chatbot_role) as conn:
        state, existing = await idempotency_repo.acquire_idempotency_key(
            conn,
            user_id=caller.user_id,
            endpoint="/api/agent/chat",
            key=idem_key,
            request_hash=req_hash,
        )
        if state == "CONFLICT":
            raise ApiError(
                409,
                "idempotency_conflict",
                "Idempotency-Key already used with a different request payload",
            )
        if state == "IN_PROGRESS":
            recheck_run = run_manager.get(caller.user_id, idem_key)
            if recheck_run is not None:
                return StreamingResponse(
                    recheck_run.subscribe(after_seq=after_seq),
                    media_type="text/event-stream",
                    headers=_SSE_HEADERS,
                )

            async def _poll_remote_run() -> AsyncIterator[str]:
                yield _format_sse("started", {"thread_id": thread_id, "request_id": req_id, "resumed": True})
                deadline = time.monotonic() + 60.0
                last_heartbeat = time.monotonic()
                while time.monotonic() < deadline:
                    await asyncio.sleep(1.0)
                    local_run = run_manager.get(caller.user_id, idem_key)
                    if local_run is not None:
                        async for chunk in local_run.subscribe():
                            yield chunk
                        return
                    assert db.app_pool is not None
                    async with rls_transaction(
                        db.app_pool, caller, set_chatbot_role=settings.db_set_chatbot_role
                    ) as poll_conn:
                        rec = await idempotency_repo.get_idempotency_record(
                            poll_conn,
                            user_id=caller.user_id,
                            endpoint="/api/agent/chat",
                            key=idem_key,
                        )
                    if rec is None:
                        break
                    if rec.get("status") == "COMPLETED":
                        stored_resp = rec.get("stored_response") or {}
                        for ev in stored_resp.get("events", []):
                            yield _format_sse(str(ev["event"]), dict(ev["data"]))
                        return
                    if rec.get("status") == "FAILED":
                        yield _format_sse(
                            "error",
                            {
                                "code": "agent_error",
                                "message": "Previous attempt failed. Please retry.",
                                "request_id": req_id,
                            },
                        )
                        yield _format_sse(
                            "done",
                            {
                                "thread_id": thread_id,
                                "content": "",
                                "tool_events": [],
                                "cards": [],
                                "pending_hitl": None,
                            },
                        )
                        return
                    if time.monotonic() - last_heartbeat >= 15.0:
                        last_heartbeat = time.monotonic()
                        yield ": keep-alive\n\n"
                yield _format_sse(
                    "error",
                    {
                        "code": "request_timeout",
                        "message": "Request is taking longer than expected. Please retry.",
                        "request_id": req_id,
                    },
                )
                yield _format_sse(
                    "done",
                    {
                        "thread_id": thread_id,
                        "content": "",
                        "tool_events": [],
                        "cards": [],
                        "pending_hitl": None,
                    },
                )

            return StreamingResponse(_poll_remote_run(), media_type="text/event-stream", headers=_SSE_HEADERS)
        if state == "REPLAY" and existing is not None:
            stored = existing.get("stored_response") or {}

            async def _replay_stream() -> AsyncIterator[str]:
                yield _format_sse("started", {"thread_id": thread_id, "request_id": req_id, "replay": True})
                for ev in stored.get("events", []):
                    ev_seq = ev.get("seq")
                    if isinstance(ev_seq, int) and ev_seq <= after_seq:
                        continue
                    yield _format_sse(str(ev["event"]), dict(ev["data"]))

            return StreamingResponse(_replay_stream(), media_type="text/event-stream", headers=_SSE_HEADERS)

        # Verify thread ownership if existing thread_id supplied
        existing_thread = await conversation_repo.get_thread(conn, thread_id)
        if existing_thread is not None and int(existing_thread["user_id"]) != caller.user_id:
            raise ApiError(403, "forbidden", "Thread does not belong to the signed-in user")

        is_greeting = _is_greeting_message(payload.message)
        existing_title = str(existing_thread.get("title") or "").strip() if existing_thread else ""
        computed_title: str | None = None
        if not is_greeting:
            computed_title = payload.message.strip()[:40]

        await conversation_repo.ensure_thread(
            conn,
            thread_id=thread_id,
            user_id=caller.user_id,
            active_role=caller.role.value,
            title=computed_title,
        )
        # Section 10.5: Replace empty or greeting-only title with first real request
        resolved_thread_title = existing_title or computed_title
        if not is_greeting and (not existing_title or _is_greeting_message(existing_title)):
            await conversation_repo.update_thread_title(
                conn,
                thread_id=thread_id,
                user_id=caller.user_id,
                title=payload.message.strip()[:40],
            )
            resolved_thread_title = payload.message.strip()[:40]
        history_rows, _, _ = await conversation_repo.list_messages_paginated(
            conn, thread_id=thread_id, user_id=caller.user_id, limit=20
        )
        pending_hitl_row = await hitl_repo.get_pending_hitl_for_thread(
            conn, thread_id=thread_id, user_id=caller.user_id
        )
        parent_msg_id = payload.edited_message_id
        branch_id = "main"
        if payload.edited_message_id is not None:
            await conversation_repo.supersede_message_branch(
                conn, thread_id=thread_id, user_id=caller.user_id, message_id=payload.edited_message_id
            )
            branch_id = f"branch-{uuid.uuid4().hex[:8]}"
        user_msg_kwargs: dict[str, Any] = {
            "thread_id": thread_id,
            "user_id": caller.user_id,
            "role": "user",
            "content": payload.message,
        }
        if parent_msg_id is not None or branch_id != "main":
            user_msg_kwargs["parent_message_id"] = parent_msg_id
            user_msg_kwargs["branch_id"] = branch_id
        user_msg_row = await conversation_repo.append_message(conn, **user_msg_kwargs)
        user_message_id = (
            int(user_msg_row["message_id"])
            if isinstance(user_msg_row, dict) and user_msg_row.get("message_id") is not None
            else None
        )

        # Section 6.3 / Failure 12: A new non-confirmation request supersedes the prior turn's pending card
        superseded_old_card = False
        if pending_hitl_row is not None and not _is_typed_confirmation(payload.message):
            await hitl_repo.supersede_pending_hitls(conn, thread_id=thread_id, user_id=caller.user_id)
            pending_hitl_row = None
            superseded_old_card = True

    # Section 5: If a confirmation card is pending AND user typed a confirmation word ("yes"/"confirm"/"ok"),
    # refuse typed text approval with ZERO LLM call and re-show the stored pending card.
    if pending_hitl_row is not None and not superseded_old_card:
        fixed_reply = "Use the Confirm button on the card above."
        pending_card_payload = hitl_repo.serialize_hitl_card(pending_hitl_row)
        pending_cards = [{"type": "hitl_confirmation", "hitl": pending_card_payload}]
        done_pending: dict[str, Any] = {
            "thread_id": thread_id,
            "user_message_id": user_message_id,
            "content": fixed_reply,
            "tool_events": [],
            "cards": pending_cards,
            "pending_hitl": pending_card_payload,
        }
        recorded_pending = [
            {
                "event": "started",
                "data": {"thread_id": thread_id, "request_id": req_id, "user_message_id": user_message_id},
            },
            {"event": "token", "data": {"delta": fixed_reply}},
            {"event": "done", "data": done_pending},
        ]
        async with rls_transaction(db.app_pool, caller, set_chatbot_role=settings.db_set_chatbot_role) as conn:
            asst_kwargs: dict[str, Any] = {
                "thread_id": thread_id,
                "user_id": caller.user_id,
                "role": "assistant",
                "content": fixed_reply,
                "cards": pending_cards,
                "hitl_id": str(pending_hitl_row["hitl_id"]),
            }
            if branch_id != "main":
                asst_kwargs["branch_id"] = branch_id
            asst_row = await conversation_repo.append_message(conn, **asst_kwargs)
            done_pending["assistant_message_id"] = (
                int(asst_row["message_id"])
                if isinstance(asst_row, dict) and asst_row.get("message_id") is not None
                else None
            )
            await idempotency_repo.complete_idempotency_key(
                conn,
                user_id=caller.user_id,
                endpoint="/api/agent/chat",
                key=idem_key,
                status_code=200,
                stored_response={"events": recorded_pending},
            )

        async def _pending_card_stream() -> AsyncIterator[str]:
            for ev in recorded_pending:
                ev_data = ev["data"]
                yield _format_sse(str(ev["event"]), ev_data if isinstance(ev_data, dict) else {})

        return StreamingResponse(_pending_card_stream(), media_type="text/event-stream", headers=_SSE_HEADERS)

    existing_pending_hitl: dict[str, Any] | None = None
    history = [{"role": r["role"], "content": r["content"]} for r in history_rows]
    orchestrator = _get_orchestrator(request)

    async def _generate_title_bg(user_msg: str) -> None:
        try:
            words = [w for w in user_msg.strip().split() if w]
            if len(words) <= 6:
                return
            llm = getattr(orchestrator, "llm", None)
            if llm is None:
                return
            res = await llm.generate(
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "Summarize the user's request into a concise 4-6 word title. "
                            "Return only the title, no quotes."
                        ),
                    },
                    {"role": "user", "content": user_msg[:400]},
                ],
                temperature=0.0,
                max_tokens=24,
            )
            title = (res.content or "").strip().strip('"').strip("'")[:80]
            if not title or db.app_pool is None:
                return
            async with rls_transaction(db.app_pool, caller, set_chatbot_role=settings.db_set_chatbot_role) as conn:
                await conversation_repo.update_thread_title(
                    conn, thread_id=thread_id, user_id=caller.user_id, title=title
                )
        except Exception:
            logger.debug("background_title_generation_skipped", exc_info=True)

    async def _run_detached(run: ActiveChatRun) -> None:
        perf = RequestPerfTracker(request_id=req_id, route="/api/agent/chat")
        perf_token = ctx_perf.set(perf)
        completed_steps: list[str] = []

        async def _emit(event_name: str, data: dict[str, Any]) -> None:
            if event_name == "tool_finished" and data.get("ok"):
                completed_steps.append(str(data.get("summary") or data.get("tool") or "step"))
            run.emit(event_name, {**data, "thread_id": thread_id})

        try:
            run.emit("started", {"thread_id": thread_id, "request_id": req_id, "user_message_id": user_message_id})
            try:
                final_state: dict[str, Any] = dict(
                    await orchestrator.run_turn(
                        caller=caller,
                        thread_id=thread_id,
                        user_message=payload.message,
                        history_messages=history,
                        request_id=req_id,
                        idempotency_key=idem_key,
                        existing_pending_hitl=existing_pending_hitl,
                        event_cb=_emit,
                    )
                )
            except Exception:
                logger.exception("agent_graph_failed", extra={"extra_data": {"request_id": req_id}})
                assert db.app_pool is not None
                job_summary = ""
                try:
                    async with rls_transaction(
                        db.app_pool, caller, set_chatbot_role=settings.db_set_chatbot_role, access="read"
                    ) as jconn:
                        jobs = await bulk_repo.list_active_bulk_jobs_for_thread(
                            jconn, thread_id=thread_id, user_id=caller.user_id
                        )
                        if jobs:
                            j = jobs[0]
                            job_summary = (
                                f" {int(j.get('processed_rows') or 0):,} of {int(j.get('total_rows') or 0):,} done, "
                                "job stopped, resume available."
                            )
                except Exception:
                    job_summary = ""
                if completed_steps or job_summary:
                    recovery_msg = (
                        "Stopped after completing: "
                        f"{', '.join(completed_steps) if completed_steps else 'partial write'}."
                        f"{job_summary}"
                    )
                else:
                    recovery_msg = "Agent execution failed before any changes were committed. Please retry."
                err_data = {
                    "code": "agent_error",
                    "message": recovery_msg,
                    "request_id": req_id,
                    "thread_id": thread_id,
                }
                done_err: dict[str, Any] = {
                    "thread_id": thread_id,
                    "content": recovery_msg if (completed_steps or job_summary) else "",
                    "tool_events": [],
                    "cards": [],
                    "pending_hitl": None,
                }
                run.emit("error", err_data)
                run.emit("done", done_err)
                async with rls_transaction(db.app_pool, caller, set_chatbot_role=settings.db_set_chatbot_role) as conn:
                    if completed_steps or job_summary:
                        await conversation_repo.append_message(
                            conn,
                            thread_id=thread_id,
                            user_id=caller.user_id,
                            role="assistant",
                            content=recovery_msg,
                            branch_id=branch_id,
                        )
                    await idempotency_repo.complete_idempotency_key(
                        conn,
                        user_id=caller.user_id,
                        endpoint="/api/agent/chat",
                        key=idem_key,
                        status_code=500,
                        stored_response={"events": run.recorded_events_payload()},
                        failed=True,
                    )
                return

            reply_text = str(final_state.get("final_response") or "")
            pending_hitl = final_state.get("pending_hitl")
            specialist_outputs = list(final_state.get("specialist_outputs") or [])
            expects_card = bool(final_state.get("expects_confirmation_card", False))
            cards = list(final_state.get("cards") or [])
            reply_text, contract_err = enforce_output_contract(
                reply_text=reply_text,
                pending_hitl=pending_hitl,
                specialist_outputs=specialist_outputs,
                expects_confirmation_card=expects_card,
                cards=cards,
            )
            if contract_err:
                run.emit(
                    "error",
                    {
                        "code": contract_err,
                        "message": reply_text,
                        "request_id": req_id,
                    },
                )
            elif final_state.get("error_message"):
                run.emit(
                    "error",
                    {
                        "code": "llm_or_agent_error",
                        "message": str(final_state["error_message"]),
                        "request_id": req_id,
                    },
                )

            async for chunk in chunk_text_for_sse(reply_text):
                run.emit("token", {"delta": chunk})

            hitl_id = (
                str(pending_hitl["hitl_id"]) if isinstance(pending_hitl, dict) and pending_hitl.get("hitl_id") else None
            )
            tool_events = list(final_state.get("tool_events") or [])

            done_data: dict[str, Any] = {
                "thread_id": thread_id,
                "thread_title": resolved_thread_title,
                "user_message_id": user_message_id,
                "content": reply_text,
                "tool_events": tool_events,
                "cards": cards,
                "pending_hitl": pending_hitl,
            }
            recorded_for_db = [*run.recorded_events_payload(), {"event": "done", "data": done_data}]

            assert db.app_pool is not None
            async with rls_transaction(db.app_pool, caller, set_chatbot_role=settings.db_set_chatbot_role) as conn:
                asst_msg_kwargs: dict[str, Any] = {
                    "thread_id": thread_id,
                    "user_id": caller.user_id,
                    "role": "assistant",
                    "content": reply_text,
                    "tool_events": tool_events,
                    "cards": cards,
                    "hitl_id": hitl_id,
                }
                if branch_id != "main":
                    asst_msg_kwargs["branch_id"] = branch_id
                asst_msg = await conversation_repo.append_message(conn, **asst_msg_kwargs)
                done_data["assistant_message_id"] = (
                    int(asst_msg["message_id"])
                    if isinstance(asst_msg, dict) and asst_msg.get("message_id") is not None
                    else None
                )
                await idempotency_repo.complete_idempotency_key(
                    conn,
                    user_id=caller.user_id,
                    endpoint="/api/agent/chat",
                    key=idem_key,
                    status_code=200,
                    stored_response={"events": recorded_for_db},
                )

            if not history and reply_text:
                asyncio.create_task(_generate_title_bg(payload.message))

            run.emit("done", done_data)
        except Exception:
            logger.exception("sse_stream_unhandled_error", extra={"extra_data": {"request_id": req_id}})
            err_data = {"code": "stream_error", "message": "Streaming interrupted unexpectedly", "request_id": req_id}
            done_err = {
                "thread_id": thread_id,
                "content": "",
                "tool_events": [],
                "cards": [],
                "pending_hitl": None,
            }
            run.emit("error", err_data)
            run.emit("done", done_err)
        finally:
            perf.emit_summary_log()
            ctx_perf.reset(perf_token)

    active_run = run_manager.start(
        user_id=caller.user_id,
        idempotency_key=idem_key,
        request_hash=req_hash,
        thread_id=thread_id,
        runner=_run_detached,
    )
    return StreamingResponse(active_run.subscribe(), media_type="text/event-stream", headers=_SSE_HEADERS)


@router.post("/confirm")
async def confirm_hitl(
    payload: ConfirmRequest,
    request: Request,
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
    db: DatabaseManager = Depends(get_db_manager),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    """Approve or reject a pending HITL request (idempotent, user & thread bound, expiry enforced)."""
    assert db.app_pool is not None
    req_id = getattr(request.state, "request_id", str(uuid.uuid4()))

    tool_to_run: str | None = None
    tool_args: dict[str, Any] = {}
    action_name = ""

    async with rls_transaction(db.app_pool, caller, set_chatbot_role=settings.db_set_chatbot_role) as conn:
        hitl = await hitl_repo.get_hitl_for_update(conn, payload.hitl_id)
        if hitl is None:
            raise ApiError(404, "not_found", "Confirmation request not found")

        if int(hitl["user_id"]) != caller.user_id or str(hitl["thread_id"]) != payload.thread_id:
            raise ApiError(403, "forbidden", "Confirmation request is bound to a different user or thread")

        status = str(hitl["status"])
        if status in {"EXECUTED", "REJECTED", "EXPIRED", "SUPERSEDED"}:
            return {
                "hitl_id": str(hitl["hitl_id"]),
                "thread_id": str(hitl["thread_id"]),
                "status": status,
                "idempotent_replay": True,
                "result": hitl.get("decision_result"),
            }
        # Allow retrying a FAILED card on APPROVE (Failure 15)
        if status == "FAILED" and payload.decision != "APPROVE":
            return {
                "hitl_id": str(hitl["hitl_id"]),
                "thread_id": str(hitl["thread_id"]),
                "status": status,
                "idempotent_replay": True,
                "result": hitl.get("decision_result"),
            }

        expires_at = hitl["expires_at"]
        if isinstance(expires_at, datetime) and expires_at <= datetime.now(UTC):
            expired_res = {"message": "Confirmation request expired; no action taken."}
            await hitl_repo.update_hitl_decision(conn, payload.hitl_id, status="EXPIRED", decision_result=expired_res)
            await audit_repo.append_audit_log(
                conn,
                actor_user_id=caller.user_id,
                actor_role=caller.role.value,
                action_type="HITL_EXPIRED",
                tool_name=str(hitl["tool_name"]),
                args=dict(hitl.get("tool_args") or {}),
                result_status="EXPIRED",
                result_summary=expired_res,
                thread_id=payload.thread_id,
                request_id=req_id,
            )
            return {
                "hitl_id": payload.hitl_id,
                "thread_id": payload.thread_id,
                "status": "EXPIRED",
                "idempotent_replay": False,
                "result": expired_res,
            }

        action_name = str(hitl["action_name"])
        if payload.decision == "REJECT":
            rej_res = {"message": f"{action_name} cancelled by user."}
            await hitl_repo.update_hitl_decision(conn, payload.hitl_id, status="REJECTED", decision_result=rej_res)
            await audit_repo.append_audit_log(
                conn,
                actor_user_id=caller.user_id,
                actor_role=caller.role.value,
                action_type="HITL_REJECTED",
                tool_name=str(hitl["tool_name"]),
                args=dict(hitl.get("tool_args") or {}),
                result_status="REJECTED",
                result_summary=rej_res,
                thread_id=payload.thread_id,
                request_id=req_id,
            )
            await conversation_repo.append_message(
                conn,
                thread_id=payload.thread_id,
                user_id=caller.user_id,
                role="system",
                content=f"Action cancelled: {action_name}.",
                hitl_id=payload.hitl_id,
            )
            await conversation_repo.bump_thread_version(conn, thread_id=payload.thread_id, user_id=caller.user_id)
            HITL_DECISIONS_TOTAL.labels(action=action_name, decision="REJECT").inc()
            return {
                "hitl_id": payload.hitl_id,
                "thread_id": payload.thread_id,
                "status": "REJECTED",
                "idempotent_replay": False,
                "result": rej_res,
            }

        # Mark APPROVED before executing
        await hitl_repo.update_hitl_decision(
            conn, payload.hitl_id, status="APPROVED", decision_result={"approved_by": caller.user_id}
        )
        await audit_repo.append_audit_log(
            conn,
            actor_user_id=caller.user_id,
            actor_role=caller.role.value,
            action_type="HITL_APPROVED",
            tool_name=str(hitl["tool_name"]),
            args=dict(hitl.get("tool_args") or {}),
            result_status="APPROVED",
            result_summary={"hitl_id": payload.hitl_id},
            thread_id=payload.thread_id,
            request_id=req_id,
        )
        tool_to_run = str(hitl["tool_name"])
        tool_args = dict(hitl.get("tool_args") or {})
        hitl_snapshot = dict(hitl)

    assert tool_to_run is not None
    hitl_meta = dict(hitl_snapshot.get("metadata") or {})
    if payload.decision == "APPROVE":
        if hitl_meta.get("requires_second_click") and not payload.confirmed_mismatch:
            raise ApiError(
                400,
                "mismatch_confirmation_required",
                "Click 'Confirm this record' to confirm the name mismatch before executing.",
            )
        if int(hitl_meta.get("invalid_count") or 0) > 0 and not payload.proceed_valid_only:
            raise ApiError(
                400,
                "invalid_rows_present",
                "Staged set has invalid rows. Select 'Run valid rows only' on the card or fix the invalid rows.",
            )
        if payload.apply_to_linked_record:
            if tool_to_run == "delete_trainer":
                tool_args = {**tool_args, "include_linked_user": True}
            elif tool_to_run == "delete_user":
                tool_args = {**tool_args, "include_linked_trainer": True}

    bulk_job_id: str | None = None
    try:
        if tool_to_run in {"propose_bulk_change", "stage_bulk_write"}:
            bulk_args = dict(tool_args)
            if tool_to_run == "stage_bulk_write":
                op_map = {
                    ("create", "cohort"): "create_cohorts",
                    ("create", "trainer"): "create_trainers",
                    ("update", "cohort"): "update_cohorts",
                    ("update", "trainer"): "update_trainers",
                }
                bulk_args["operation"] = op_map[(str(bulk_args["operation"]), str(bulk_args["entity"]))]
            engine = BulkJobEngine(db, settings)
            try:
                job_result = await engine.execute_from_hitl(
                    caller=caller,
                    hitl_row=hitl_snapshot,
                    args=bulk_args,
                    request_id=req_id,
                )
                bulk_job_id = str(job_result["job_id"])
                stored = dict(job_result.get("stored_summary") or {})
                ok_flag = str(job_result.get("status")) in {"COMPLETED", "PARTIAL_FAILURE"}
                BULK_REQUESTS_TOTAL.labels(
                    operation=str(bulk_args.get("operation", "unknown")),
                    status=str(job_result.get("status", "unknown")).lower(),
                ).inc()
                exec_result = ToolExecutionResult(
                    ok=ok_flag,
                    tool_name=tool_to_run,
                    data={
                        "bulk_job": {
                            "job_id": bulk_job_id,
                            "status": job_result.get("status"),
                            "total_rows": job_result.get("total_rows"),
                            "processed_rows": job_result.get("processed_rows"),
                            "succeeded_rows": job_result.get("succeeded_rows"),
                            "failed_rows": job_result.get("failed_rows"),
                            "skipped_rows": job_result.get("skipped_rows"),
                            "failed_items": stored.get("failed_items", []),
                        }
                    },
                )
            except BulkValidationError as bexc:
                exec_result = ToolExecutionResult(
                    ok=False,
                    tool_name=tool_to_run,
                    error=ToolErrorModel(
                        code=ToolErrorCode.CONFLICT
                        if bexc.code in {"STALE_SNAPSHOT", "CONFLICT"}
                        else ToolErrorCode.VALIDATION_ERROR,
                        message=bexc.message,
                        details={**bexc.details, "reason_code": bexc.code, "failed_step": tool_to_run},
                    ),
                )
        else:
            mcp_client = _get_mcp_client(request)
            exec_result = await mcp_client.call_tool(
                caller=caller,
                tool_name=tool_to_run,
                arguments=tool_args,
                thread_id=payload.thread_id,
                request_id=req_id,
                hitl_approved=True,
            )
    except Exception as exc:
        logger.exception("hitl_confirm_execution_failed", extra={"extra_data": {"hitl_id": payload.hitl_id}})
        exec_result = ToolExecutionResult(
            ok=False,
            tool_name=tool_to_run,
            error=ToolErrorModel(
                code=ToolErrorCode.TRANSIENT,
                message=f"{action_name} failed ({type(exc).__name__}): {exc}",
                details={"reason_code": type(exc).__name__, "failed_step": tool_to_run},
            ),
        )
    final_status = "EXECUTED" if exec_result.ok else "FAILED"
    decision_payload = exec_result.model_dump(mode="json")

    async with rls_transaction(db.app_pool, caller, set_chatbot_role=settings.db_set_chatbot_role) as conn:
        await hitl_repo.update_hitl_decision(
            conn,
            payload.hitl_id,
            status=final_status,
            decision_result=decision_payload,
            bulk_job_id=bulk_job_id,
        )
        summary_msg = _format_post_commit_summary(action_name, exec_result)
        await conversation_repo.append_message(
            conn,
            thread_id=payload.thread_id,
            user_id=caller.user_id,
            role="system",
            content=summary_msg,
            cards=exec_result.cards,
            hitl_id=payload.hitl_id,
        )

    err_details = (exec_result.error.details or {}) if (not exec_result.ok and exec_result.error) else {}
    HITL_DECISIONS_TOTAL.labels(action=action_name, decision="APPROVE").inc()
    return {
        "hitl_id": payload.hitl_id,
        "thread_id": payload.thread_id,
        "status": final_status,
        "bulk_job_id": bulk_job_id,
        "idempotent_replay": False,
        "confirmation_message": summary_msg,
        "reason_code": err_details.get("reason_code") if not exec_result.ok else None,
        "failed_step": err_details.get("failed_step") if not exec_result.ok else None,
        "retryable": not exec_result.ok,
        "result": decision_payload,
    }


def _format_post_commit_summary(action_name: str, exec_result: Any) -> str:
    if not exec_result.ok:
        return f"Confirmed {action_name} failed: {exec_result.error.message if exec_result.error else 'Error'}"
    data = exec_result.data or {}
    if isinstance(data.get("trainers"), list) and data["trainers"]:
        parts = [
            f"{t.get('name', t.get('trainer_id'))}: {t.get('available_from')} to {t.get('available_till')}"
            for t in data["trainers"]
        ]
        return f"Confirmed and executed: {action_name}. Stored records: {'; '.join(parts)}."
    if isinstance(data.get("cohorts"), list) and data["cohorts"]:
        parts = [f"{c.get('cohort_code', c.get('cohort_id'))} ({c.get('status')})" for c in data["cohorts"]]
        return f"Confirmed and executed: {action_name}. Stored cohorts: {', '.join(parts)}."
    if isinstance(data.get("cohort"), dict):
        c = data["cohort"]
        return f"Confirmed and executed: {action_name}. Cohort {c.get('cohort_code')} is now {c.get('status')}" + (
            f" (trainer: {c.get('assigned_trainer_name')})." if c.get("assigned_trainer_name") else "."
        )
    if isinstance(data.get("bulk_job"), dict):
        bj = data["bulk_job"]
        failed_cnt = int(bj.get("failed_rows") or 0)
        skipped_cnt = int(bj.get("skipped_rows") or 0)
        return (
            f"Bulk job {bj.get('status')}: {bj.get('succeeded_rows', 0)}/{bj.get('total_rows', 0)} succeeded, "
            f"{failed_cnt} failed, {skipped_cnt} skipped (job_id: {bj.get('job_id')})."
        )
    if isinstance(data.get("trainer"), dict):
        t = data["trainer"]
        return (
            f"Confirmed and executed: {action_name}. "
            f"Trainer {t.get('name')} window: {t.get('available_from')} to {t.get('available_till')}."
        )
    return f"Confirmed and executed: {action_name}."


@router.post("/email-sync")
async def run_email_sync(
    request: Request,
    caller: CallerContext = Depends(require_roles(Role.COACH)),  # noqa: B008
) -> dict[str, Any]:
    """Coach-only deterministic + LLM email-to-cohort intake sync."""
    req_id = getattr(request.state, "request_id", str(uuid.uuid4()))
    svc = _get_email_sync(request)
    try:
        outcomes = await svc.sync_coach_inbox(caller, req_id)
    except EmailSyncConflictError as exc:
        raise ApiError(409, "sync_in_progress", str(exc)) from exc
    return {"processed_count": len(outcomes), "outcomes": outcomes}


@router.get("/suggestions")
async def get_suggestions(
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
) -> dict[str, Any]:
    """Return up to 4 role-scoped suggested prompts from the server (zero hardcoded prompts in frontend)."""
    if caller.role == Role.ADMIN:
        prompts = [
            "Show active cohorts",
            "List all trainers and their workload",
            "Check unassigned cohorts",
            "Show recent notifications",
        ]
    elif caller.role == Role.COACH:
        prompts = [
            "Show my active cohorts",
            "Find available trainers",
            "Check my unprocessed emails",
            "Show recent notifications",
        ]
    else:
        prompts = [
            "Show my assigned cohorts",
            "What is my current workload capacity?",
            "Show recent notifications",
        ]
    return {"suggestions": prompts[:4]}


@router.get("/threads")
async def list_threads(
    limit: int = Query(default=30, ge=1, le=50),
    cursor: str | None = Query(default=None, max_length=256),
    q: str | None = Query(default=None, max_length=120),
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
    db: DatabaseManager = Depends(get_db_manager),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    assert db.app_pool is not None
    async with rls_transaction(db.app_pool, caller, set_chatbot_role=settings.db_set_chatbot_role) as conn:
        items, next_cursor, has_more = await conversation_repo.list_threads_paginated(
            conn, caller.user_id, limit=limit, cursor=cursor, query=q
        )
    return {"threads": items, "items": items, "next_cursor": next_cursor, "has_more": has_more}


class RenameThreadBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=40)


@router.patch("/threads/{thread_id}")
async def rename_thread(
    thread_id: str,
    body: RenameThreadBody,
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
    db: DatabaseManager = Depends(get_db_manager),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    assert db.app_pool is not None
    cleaned = body.title.strip()[:40]
    async with rls_transaction(db.app_pool, caller, set_chatbot_role=settings.db_set_chatbot_role) as conn:
        thread = await conversation_repo.get_thread(conn, thread_id)
        if thread is None or int(thread["user_id"]) != caller.user_id:
            raise ApiError(404, "not_found", "Thread not found")
        await conversation_repo.update_thread_title(conn, thread_id=thread_id, user_id=caller.user_id, title=cleaned)
    return {"thread_id": thread_id, "title": cleaned}


@router.get("/history")
async def get_history(
    thread_id: str = Query(min_length=1, max_length=128),
    limit: int = Query(default=50, ge=1, le=100),
    before_cursor: str | None = Query(default=None, max_length=128),
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
    db: DatabaseManager = Depends(get_db_manager),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    assert db.app_pool is not None
    async with rls_transaction(db.app_pool, caller, set_chatbot_role=settings.db_set_chatbot_role) as conn:
        thread = await conversation_repo.get_thread(conn, thread_id)
        if thread is not None and int(thread["user_id"]) != caller.user_id:
            raise ApiError(404, "not_found", "Thread not found")
        thread_version = int(thread.get("version") or 1) if thread else 1
        items, next_cursor, has_more = await conversation_repo.list_messages_paginated(
            conn, thread_id=thread_id, user_id=caller.user_id, limit=limit, before_cursor=before_cursor
        )
        hitl_ids = [str(m["hitl_id"]) for m in items if m.get("hitl_id")]
        hitl_map = await hitl_repo.get_hitls_by_ids(conn, hitl_ids, user_id=caller.user_id)
        for m in items:
            cards = m.get("cards") or []
            if isinstance(cards, list) and m.get("hitl_id") and str(m["hitl_id"]) in hitl_map:
                fresh_card = hitl_repo.serialize_hitl_card(hitl_map[str(m["hitl_id"])])
                updated_cards = []
                replaced = False
                for c in cards:
                    if isinstance(c, dict) and c.get("type") == "hitl_confirmation":
                        updated_cards.append({"type": "hitl_confirmation", "hitl": fresh_card})
                        replaced = True
                    else:
                        updated_cards.append(c)
                if not replaced:
                    updated_cards.append({"type": "hitl_confirmation", "hitl": fresh_card})
                m["cards"] = updated_cards
        pending_row = await hitl_repo.get_pending_hitl_for_thread(conn, thread_id=thread_id, user_id=caller.user_id)
        pending_hitl = hitl_repo.serialize_hitl_card(pending_row) if pending_row else None
        active_jobs = await bulk_repo.list_active_bulk_jobs_for_thread(
            conn, thread_id=thread_id, user_id=caller.user_id
        )
    return {
        "thread_id": thread_id,
        "thread_title": thread.get("title") if thread else None,
        "thread_version": thread_version,
        "messages": items,
        "next_cursor": next_cursor,
        "has_more": has_more,
        "pending_hitl": pending_hitl,
        "active_bulk_jobs": [
            {**j, "job_id": str(j["job_id"]), "hitl_id": str(j["hitl_id"]) if j.get("hitl_id") else None}
            for j in active_jobs
        ],
    }


@router.get("/threads/{thread_id}/state")
async def get_thread_state(
    thread_id: str,
    after_sequence: int = Query(default=0, ge=0),
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
    db: DatabaseManager = Depends(get_db_manager),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    """Lightweight multi-tab sync endpoint returning thread version, delta messages, pending card, and active jobs."""
    assert db.app_pool is not None
    async with rls_transaction(db.app_pool, caller, set_chatbot_role=settings.db_set_chatbot_role) as conn:
        thread = await conversation_repo.get_thread(conn, thread_id)
        if thread is None:
            return {
                "thread_id": thread_id,
                "version": 0,
                "new_messages": [],
                "pending_hitl": None,
                "active_bulk_jobs": [],
            }
        if int(thread["user_id"]) != caller.user_id:
            raise ApiError(404, "not_found", "Thread not found")
        new_msgs = await conversation_repo.list_messages_after_sequence(
            conn, thread_id=thread_id, user_id=caller.user_id, after_sequence=after_sequence
        )
        pending_row = await hitl_repo.get_pending_hitl_for_thread(conn, thread_id=thread_id, user_id=caller.user_id)
        active_jobs = await bulk_repo.list_active_bulk_jobs_for_thread(
            conn, thread_id=thread_id, user_id=caller.user_id
        )
    return {
        "thread_id": thread_id,
        "version": int(thread.get("version") or 1),
        "new_messages": new_msgs,
        "pending_hitl": hitl_repo.serialize_hitl_card(pending_row) if pending_row else None,
        "active_bulk_jobs": [
            {**j, "job_id": str(j["job_id"]), "hitl_id": str(j["hitl_id"]) if j.get("hitl_id") else None}
            for j in active_jobs
        ],
    }


@router.get("/snapshots/{snapshot_id}/rows")
async def get_snapshot_rows(
    snapshot_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
    db: DatabaseManager = Depends(get_db_manager),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    assert db.app_pool is not None
    async with rls_transaction(
        db.app_pool, caller, set_chatbot_role=settings.db_set_chatbot_role, access="read"
    ) as conn:
        snap = await snapshot_repo.get_snapshot(conn, snapshot_id)
        if snap is None:
            raise ApiError(404, "not_found", "Snapshot not found")
        if caller.role != Role.ADMIN and int(snap["user_id"]) != caller.user_id:
            raise ApiError(403, "forbidden", "Snapshot belongs to another user")
        return await snapshot_repo.get_snapshot_rows_page(conn, caller, snap, limit=limit, offset=offset)


@router.get("/bulk-jobs/{job_id}")
async def get_bulk_job(
    job_id: str,
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
    db: DatabaseManager = Depends(get_db_manager),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    assert db.app_pool is not None
    async with rls_transaction(
        db.app_pool, caller, set_chatbot_role=settings.db_set_chatbot_role, access="read"
    ) as conn:
        job = await bulk_repo.get_bulk_job(conn, job_id)
        if job is None:
            raise ApiError(404, "not_found", "Bulk job not found")
        if caller.role != Role.ADMIN and int(job["user_id"]) != caller.user_id:
            raise ApiError(403, "forbidden", "Bulk job belongs to another user")
        failed = await bulk_repo.list_job_items(conn, job_id=job_id, status="FAILED", limit=100)
    return {
        "job_id": str(job["job_id"]),
        "entity": job["entity"],
        "operation": job["operation"],
        "status": job["status"],
        "total_rows": job["total_rows"],
        "processed_rows": job["processed_rows"],
        "succeeded_rows": job["succeeded_rows"],
        "failed_rows": job["failed_rows"],
        "skipped_rows": job["skipped_rows"],
        "last_committed_chunk": job["last_committed_chunk"],
        "stored_summary": job.get("stored_summary") or {},
        "failed_items": [
            {"entity_id": it.get("entity_id"), "row_index": it.get("row_index"), "reason": it.get("error_reason")}
            for it in failed
        ],
    }


@router.post("/bulk-jobs/{job_id}/resume")
async def resume_bulk_job(
    job_id: str,
    request: Request,
    caller: CallerContext = Depends(require_roles(Role.ADMIN, Role.COACH)),  # noqa: B008
    db: DatabaseManager = Depends(get_db_manager),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    assert db.app_pool is not None
    req_id = getattr(request.state, "request_id", str(uuid.uuid4()))
    async with rls_transaction(
        db.app_pool, caller, set_chatbot_role=settings.db_set_chatbot_role, access="read"
    ) as conn:
        job = await bulk_repo.get_bulk_job(conn, job_id)
        if job is None:
            raise ApiError(404, "not_found", "Bulk job not found")
        if caller.role != Role.ADMIN and int(job["user_id"]) != caller.user_id:
            raise ApiError(403, "forbidden", "Bulk job belongs to another user")
    engine = BulkJobEngine(db, settings)
    done = await engine.run_job(caller=caller, job_id=job_id, request_id=req_id)
    return {
        "job_id": str(done["job_id"]),
        "status": done["status"],
        "total_rows": done["total_rows"],
        "processed_rows": done["processed_rows"],
        "succeeded_rows": done["succeeded_rows"],
        "failed_rows": done["failed_rows"],
        "skipped_rows": done["skipped_rows"],
        "stored_summary": done.get("stored_summary") or {},
    }

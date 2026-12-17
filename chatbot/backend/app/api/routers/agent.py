"""Agent endpoints: chat (SSE + Idempotency), confirm (HITL), email-sync, and history."""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from app.agents.email_sync_service import EmailSyncConflictError, EmailSyncService
from app.agents.graph import AgentOrchestrator, chunk_text_for_sse
from app.api.dependencies import get_current_caller, get_db_manager, require_roles
from app.api.errors import ApiError
from app.auth.models import CallerContext, Role
from app.config import Settings, get_settings
from app.db import audit_repo, conversation_repo, hitl_repo, idempotency_repo
from app.db.pool import DatabaseManager
from app.db.transactions import rls_transaction
from app.mcp_server.client import MCPToolClient
from app.observability.logging import ctx_thread_id
from app.observability.metrics import HITL_DECISIONS_TOTAL

router = APIRouter(prefix="/agent", tags=["agent"])


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    thread_id: str | None = Field(default=None, min_length=1, max_length=128)
    message: str = Field(min_length=1, max_length=4000)


class ConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hitl_id: str = Field(min_length=8, max_length=64)
    thread_id: str = Field(min_length=1, max_length=128)
    decision: Literal["APPROVE", "REJECT"]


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
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
    db: DatabaseManager = Depends(get_db_manager),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> StreamingResponse:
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
            raise ApiError(
                409,
                "request_in_progress",
                "A request with this Idempotency-Key is currently executing",
            )
        if state == "REPLAY" and existing is not None:
            stored = existing.get("stored_response") or {}

            async def _replay_stream() -> AsyncIterator[str]:
                for ev in stored.get("events", []):
                    yield _format_sse(str(ev["event"]), dict(ev["data"]))

            return StreamingResponse(_replay_stream(), media_type="text/event-stream")

        # Verify thread ownership if existing thread_id supplied
        existing_thread = await conversation_repo.get_thread(conn, thread_id)
        if existing_thread is not None and int(existing_thread["user_id"]) != caller.user_id:
            raise ApiError(403, "forbidden", "Thread does not belong to the signed-in user")

        await conversation_repo.ensure_thread(
            conn,
            thread_id=thread_id,
            user_id=caller.user_id,
            active_role=caller.role.value,
            title=payload.message.strip()[:80],
        )
        history_rows, _, _ = await conversation_repo.list_messages_paginated(
            conn, thread_id=thread_id, user_id=caller.user_id, limit=20
        )
        await conversation_repo.append_message(
            conn,
            thread_id=thread_id,
            user_id=caller.user_id,
            role="user",
            content=payload.message,
        )

    history = [{"role": r["role"], "content": r["content"]} for r in history_rows]
    orchestrator = _get_orchestrator(request)

    async def _live_stream() -> AsyncIterator[str]:
        queue: asyncio.Queue[tuple[str, dict[str, Any]]] = asyncio.Queue()
        recorded_events: list[dict[str, Any]] = []

        async def _emit(event_name: str, data: dict[str, Any]) -> None:
            await queue.put((event_name, data))

        async def _run_graph() -> dict[str, Any]:
            return dict(
                await orchestrator.run_turn(
                    caller=caller,
                    thread_id=thread_id,
                    user_message=payload.message,
                    history_messages=history,
                    request_id=req_id,
                    idempotency_key=idem_key,
                    event_cb=_emit,
                )
            )

        task = asyncio.create_task(_run_graph())
        while not task.done() or not queue.empty():
            try:
                ev_name, ev_data = await asyncio.wait_for(queue.get(), timeout=0.05)
                recorded_events.append({"event": ev_name, "data": ev_data})
                yield _format_sse(ev_name, ev_data)
            except TimeoutError:
                continue

        try:
            final_state = await task
        except Exception:
            err_data = {"code": "agent_error", "message": "Agent execution failed", "request_id": req_id}
            recorded_events.append({"event": "error", "data": err_data})
            yield _format_sse("error", err_data)
            assert db.app_pool is not None
            async with rls_transaction(db.app_pool, caller, set_chatbot_role=settings.db_set_chatbot_role) as conn:
                await idempotency_repo.complete_idempotency_key(
                    conn,
                    user_id=caller.user_id,
                    endpoint="/api/agent/chat",
                    key=idem_key,
                    status_code=500,
                    stored_response={"events": recorded_events},
                    failed=True,
                )
            return

        reply_text = str(final_state.get("final_response") or "")
        if final_state.get("error_message"):
            err_data = {
                "code": "llm_or_agent_error",
                "message": str(final_state["error_message"]),
                "request_id": req_id,
            }
            recorded_events.append({"event": "error", "data": err_data})
            yield _format_sse("error", err_data)

        async for chunk in chunk_text_for_sse(reply_text):
            tok_data = {"delta": chunk}
            recorded_events.append({"event": "token", "data": tok_data})
            yield _format_sse("token", tok_data)

        pending_hitl = final_state.get("pending_hitl")
        hitl_id = (
            str(pending_hitl["hitl_id"]) if isinstance(pending_hitl, dict) and pending_hitl.get("hitl_id") else None
        )
        tool_events = list(final_state.get("tool_events") or [])
        cards = list(final_state.get("cards") or [])

        done_data: dict[str, Any] = {
            "thread_id": thread_id,
            "content": reply_text,
            "tool_events": tool_events,
            "cards": cards,
            "pending_hitl": pending_hitl,
        }
        recorded_events.append({"event": "done", "data": done_data})

        assert db.app_pool is not None
        async with rls_transaction(db.app_pool, caller, set_chatbot_role=settings.db_set_chatbot_role) as conn:
            await conversation_repo.append_message(
                conn,
                thread_id=thread_id,
                user_id=caller.user_id,
                role="assistant",
                content=reply_text,
                tool_events=tool_events,
                cards=cards,
                hitl_id=hitl_id,
            )
            await idempotency_repo.complete_idempotency_key(
                conn,
                user_id=caller.user_id,
                endpoint="/api/agent/chat",
                key=idem_key,
                status_code=200,
                stored_response={"events": recorded_events},
            )

        yield _format_sse("done", done_data)

    return StreamingResponse(_live_stream(), media_type="text/event-stream")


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
        if status in {"EXECUTED", "REJECTED", "EXPIRED", "FAILED"}:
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

    assert tool_to_run is not None
    mcp_client = _get_mcp_client(request)
    exec_result = await mcp_client.call_tool(
        caller=caller,
        tool_name=tool_to_run,
        arguments=tool_args,
        thread_id=payload.thread_id,
        request_id=req_id,
        hitl_approved=True,
    )
    final_status = "EXECUTED" if exec_result.ok else "FAILED"
    decision_payload = exec_result.model_dump(mode="json")

    async with rls_transaction(db.app_pool, caller, set_chatbot_role=settings.db_set_chatbot_role) as conn:
        await hitl_repo.update_hitl_decision(
            conn, payload.hitl_id, status=final_status, decision_result=decision_payload
        )
        summary_msg = (
            f"Confirmed and executed: {action_name}."
            if exec_result.ok
            else f"Confirmed {action_name} failed: {exec_result.error.message if exec_result.error else 'Error'}"
        )
        await conversation_repo.append_message(
            conn,
            thread_id=payload.thread_id,
            user_id=caller.user_id,
            role="system",
            content=summary_msg,
            cards=exec_result.cards,
            hitl_id=payload.hitl_id,
        )

    HITL_DECISIONS_TOTAL.labels(action=action_name, decision="APPROVE").inc()
    return {
        "hitl_id": payload.hitl_id,
        "thread_id": payload.thread_id,
        "status": final_status,
        "idempotent_replay": False,
        "result": decision_payload,
    }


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


@router.get("/threads")
async def list_threads(
    limit: int = Query(default=20, ge=1, le=50),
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


@router.get("/history")
async def get_history(
    thread_id: str = Query(min_length=1, max_length=128),
    limit: int = Query(default=40, ge=1, le=100),
    before_cursor: str | None = Query(default=None, max_length=128),
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
    db: DatabaseManager = Depends(get_db_manager),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    assert db.app_pool is not None
    async with rls_transaction(db.app_pool, caller, set_chatbot_role=settings.db_set_chatbot_role) as conn:
        thread = await conversation_repo.get_thread(conn, thread_id)
        if thread is not None and int(thread["user_id"]) != caller.user_id:
            raise ApiError(403, "forbidden", "Thread does not belong to the signed-in user")
        items, next_cursor, has_more = await conversation_repo.list_messages_paginated(
            conn, thread_id=thread_id, user_id=caller.user_id, limit=limit, before_cursor=before_cursor
        )
    return {"thread_id": thread_id, "messages": items, "next_cursor": next_cursor, "has_more": has_more}

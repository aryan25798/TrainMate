"""Concurrency, idempotency conflict/replay, and transient retry tests."""

from __future__ import annotations

import asyncio
from typing import Any

import psycopg
import pytest
from app.auth.jwt_service import create_access_token
from app.auth.models import CallerContext
from app.config import Settings
from app.db.transactions import run_with_transient_retry
from app.main import create_app


@pytest.mark.concurrency
async def test_transient_retry_retries_serialization_and_deadlock_only() -> None:
    attempts = 0

    async def _flaky_deadlock() -> str:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise psycopg.errors.DeadlockDetected("simulated deadlock")
        return "committed"

    result = await run_with_transient_retry(_flaky_deadlock, max_attempts=3, base_delay_seconds=0.001)
    assert result == "committed"
    assert attempts == 3

    non_transient_attempts = 0

    async def _unique_violation() -> str:
        nonlocal non_transient_attempts
        non_transient_attempts += 1
        raise psycopg.errors.UniqueViolation("duplicate cohort_code")

    with pytest.raises(psycopg.errors.UniqueViolation):
        await run_with_transient_retry(_unique_violation, max_attempts=3, base_delay_seconds=0.001)
    assert non_transient_attempts == 1


@pytest.mark.concurrency
async def test_idempotency_replay_and_conflict_on_chat_endpoint(
    test_settings: Settings,
    coach_caller: CallerContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextlib import asynccontextmanager

    store: dict[tuple[int, str, str], dict[str, Any]] = {}

    @asynccontextmanager
    async def _fake_tx(pool: Any, caller: Any, **kwargs: Any) -> Any:
        yield object()

    async def _fake_acquire(conn: Any, *, user_id: int, endpoint: str, key: str, request_hash: str) -> tuple[str, Any]:
        k = (user_id, endpoint, key)
        existing = store.get(k)
        if existing is None:
            store[k] = {"request_hash": request_hash, "status": "IN_PROGRESS", "stored_response": None}
            return "NEW", None
        if existing["request_hash"] != request_hash:
            return "CONFLICT", existing
        if existing["status"] == "COMPLETED":
            return "REPLAY", existing
        return "IN_PROGRESS", existing

    async def _fake_complete(
        conn: Any,
        *,
        user_id: int,
        endpoint: str,
        key: str,
        status_code: int,
        stored_response: dict[str, Any],
        failed: bool = False,
    ) -> None:
        k = (user_id, endpoint, key)
        store[k]["status"] = "FAILED" if failed else "COMPLETED"
        store[k]["stored_response"] = stored_response

    async def _noop(*args: Any, **kwargs: Any) -> Any:
        return None

    async def _empty_paginated(*args: Any, **kwargs: Any) -> tuple[list[Any], None, bool]:
        return [], None, False

    monkeypatch.setattr("app.api.routers.agent.rls_transaction", _fake_tx)
    monkeypatch.setattr("app.db.idempotency_repo.acquire_idempotency_key", _fake_acquire)
    monkeypatch.setattr("app.db.idempotency_repo.complete_idempotency_key", _fake_complete)
    monkeypatch.setattr("app.db.conversation_repo.get_thread", _noop)
    monkeypatch.setattr("app.db.conversation_repo.ensure_thread", _noop)
    monkeypatch.setattr("app.db.conversation_repo.list_messages_paginated", _empty_paginated)
    monkeypatch.setattr("app.db.conversation_repo.append_message", _noop)
    monkeypatch.setattr("app.db.hitl_repo.get_pending_hitl_for_thread", _noop)

    orch_calls = 0

    class _FakeOrch:
        async def run_turn(self, **kwargs: Any) -> dict[str, Any]:
            nonlocal orch_calls
            orch_calls += 1
            return {"final_response": "There are 3 cohorts.", "tool_events": [], "cards": [], "pending_hitl": None}

    app = create_app(test_settings)
    app.state.db = type("DB", (), {"app_pool": object()})()
    app.state.orchestrator = _FakeOrch()

    tok, _ = create_access_token(coach_caller, test_settings)
    from httpx import ASGITransport, AsyncClient

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r1 = await client.post(
            "/api/agent/chat",
            headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": "idem-abc-1"},
            json={"thread_id": "t1", "message": "List cohorts"},
        )
        assert r1.status_code == 200
        assert "There are 3 cohorts." in r1.text
        assert orch_calls == 1

        # Replay with same key & same body -> returns stored stream without re-running agent
        r2 = await client.post(
            "/api/agent/chat",
            headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": "idem-abc-1"},
            json={"thread_id": "t1", "message": "List cohorts"},
        )
        assert r2.status_code == 200
        assert "There are 3 cohorts." in r2.text
        assert orch_calls == 1

        # Same key with different body -> 409 Conflict
        r3 = await client.post(
            "/api/agent/chat",
            headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": "idem-abc-1"},
            json={"thread_id": "t1", "message": "Delete cohort 1"},
        )
        assert r3.status_code == 409


@pytest.mark.concurrency
async def test_concurrent_coach_email_sync_conflict(
    test_settings: Settings,
    coach_caller: CallerContext,
) -> None:
    from app.agents.email_sync_service import EmailSyncConflictError

    class _BusySync:
        async def sync_coach_inbox(self, caller: CallerContext, request_id: str) -> list[dict[str, Any]]:
            raise EmailSyncConflictError("An email sync run is already in progress for your inbox")

    app = create_app(test_settings)
    app.state.email_sync = _BusySync()
    tok, _ = create_access_token(coach_caller, test_settings)

    from httpx import ASGITransport, AsyncClient

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r1, r2 = await asyncio.gather(
            client.post("/api/agent/email-sync", headers={"Authorization": f"Bearer {tok}"}),
            client.post("/api/agent/email-sync", headers={"Authorization": f"Bearer {tok}"}),
        )
        assert r1.status_code == 409
        assert r2.status_code == 409

"""Performance, reliability, concurrency, and CI budget guard tests."""

from __future__ import annotations

import asyncio
import json
import time
from contextlib import asynccontextmanager, suppress
from typing import Any

import pytest
from app.agents.graph import AgentOrchestrator
from app.auth.jwt_service import create_access_token
from app.auth.models import CallerContext
from app.config import Settings
from app.llm.base import LLMResponse, LLMToolCall, LLMUsage
from app.main import create_app
from app.observability.perf import RequestPerfTracker, ctx_perf
from httpx import ASGITransport, AsyncClient


class _FakeConn:
    """Minimal asyncpg-like connection stub for unit/load tests."""

    def __init__(self) -> None:
        self.threads: dict[str, dict[str, Any]] = {}
        self.messages: dict[str, list[dict[str, Any]]] = {}
        self.seq_counter: dict[str, int] = {}

    async def fetch(self, *args: Any, **kwargs: Any) -> list[Any]:
        return []

    async def fetchrow(self, *args: Any, **kwargs: Any) -> Any:
        return None

    async def execute(self, *args: Any, **kwargs: Any) -> str:
        return "OK"


class _FakeMCPClient:
    async def call_tool(self, name: str, args: dict[str, Any], caller: CallerContext) -> dict[str, Any]:
        return {
            "ok": True,
            "data": {"cohorts": [{"cohort_id": 1, "cohort_code": "COH-1", "status": "ACTIVE"}], "total": 1},
            "summary": "Found 1 active cohort",
        }


class _BudgetLLM:
    def __init__(self) -> None:
        self.calls = 0

    async def generate(self, **kwargs: Any) -> LLMResponse:
        self.calls += 1
        perf = ctx_perf.get()
        if self.calls == 1:
            if perf:
                perf.record_llm(
                    node="supervisor",
                    provider="openai",
                    model="gpt-4o-mini",
                    latency_ms=12.0,
                    prompt_tokens=300,
                    completion_tokens=30,
                )
            return LLMResponse(
                provider="openai",
                model="gpt-4o-mini",
                content="",
                tool_calls=(
                    LLMToolCall(
                        id="call_1",
                        name="list_cohorts",
                        arguments={"status": "ACTIVE"},
                    ),
                ),
                usage=LLMUsage(prompt_tokens=300, completion_tokens=30, total_tokens=330, latency_ms=12.0),
            )
        if perf:
            perf.record_llm(
                node="supervisor",
                provider="openai",
                model="gpt-4o-mini",
                latency_ms=10.0,
                prompt_tokens=450,
                completion_tokens=40,
            )
        return LLMResponse(
            provider="openai",
            model="gpt-4o-mini",
            content="There is 1 active cohort: COH-1.",
            tool_calls=(),
            usage=LLMUsage(prompt_tokens=450, completion_tokens=40, total_tokens=490, latency_ms=10.0),
        )


@pytest.mark.unit
async def test_ci_budget_read_only_llm_and_sql(
    test_settings: Settings,
    coach_caller: CallerContext,
) -> None:
    """CI budget guard: read-only turn must use <= 2 LLM calls and <= 15 SQL statements."""
    from langgraph.checkpoint.memory import MemorySaver

    llm = _BudgetLLM()
    orch = AgentOrchestrator(
        db=type("DB", (), {"app_pool": None, "direct_pool": None})(),  # type: ignore[arg-type]
        llm_router=llm,  # type: ignore[arg-type]
        mcp_client=_FakeMCPClient(),  # type: ignore[arg-type]
        settings=test_settings,
    )
    orch._checkpointer = MemorySaver()
    perf = RequestPerfTracker(request_id="req-budget", route="/api/agent/chat")
    tok = ctx_perf.set(perf)
    try:
        state = await orch.run_turn(
            caller=coach_caller,
            thread_id="thread-budget-1",
            user_message="Show active cohorts",
            history_messages=[],
            request_id="req-budget",
            idempotency_key="idem-budget-1",
        )
    finally:
        summary = perf.summary()
        ctx_perf.reset(tok)

    assert "COH-1" in str(state.get("final_response"))
    assert summary["llm_call_count"] <= 2
    assert summary["sql_count"] <= 15


@pytest.mark.unit
async def test_sse_stream_resilience_headers_and_error_event(
    test_settings: Settings,
    coach_caller: CallerContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify SSE headers, initial started event, and error+done emission on agent crash."""

    @asynccontextmanager
    async def _fake_tx(pool: Any, caller: Any, **kwargs: Any) -> Any:
        yield _FakeConn()

    monkeypatch.setattr("app.api.routers.agent.rls_transaction", _fake_tx)
    monkeypatch.setattr(
        "app.db.idempotency_repo.acquire_idempotency_key",
        lambda *a, **k: _async_val(("NEW", None)),
    )
    monkeypatch.setattr(
        "app.db.idempotency_repo.complete_idempotency_key",
        lambda *a, **k: _async_val(None),
    )
    monkeypatch.setattr("app.db.conversation_repo.get_thread", lambda *a, **k: _async_val(None))
    monkeypatch.setattr("app.db.conversation_repo.ensure_thread", lambda *a, **k: _async_val(None))
    monkeypatch.setattr(
        "app.db.conversation_repo.list_messages_paginated",
        lambda *a, **k: _async_val(([], None, False)),
    )
    monkeypatch.setattr("app.db.conversation_repo.append_message", lambda *a, **k: _async_val(1))
    monkeypatch.setattr("app.db.hitl_repo.get_pending_hitl_for_thread", lambda *a, **k: _async_val(None))
    monkeypatch.setattr("app.db.bulk_repo.list_active_bulk_jobs_for_thread", lambda *a, **k: _async_val([]))

    class _CrashingOrch:
        llm = None

        async def run_turn(self, **kwargs: Any) -> dict[str, Any]:
            raise RuntimeError("simulated graph failure")

    app = create_app(test_settings)
    app.state.db = type("DB", (), {"app_pool": object(), "health_check": staticmethod(lambda: _async_val(True))})()
    app.state.orchestrator = _CrashingOrch()
    app.state.ready = True

    token, _ = create_access_token(coach_caller, test_settings)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/api/agent/chat",
            headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "idem-crash-1"},
            json={"thread_id": "thread-crash-1", "message": "Hello"},
        )
    assert res.status_code == 200
    assert res.headers.get("cache-control") == "no-cache, no-transform"
    assert res.headers.get("x-accel-buffering") == "no"
    body = res.text
    assert "event: started" in body
    assert "event: error" in body
    assert "event: done" in body


@pytest.mark.unit
async def test_50_parallel_new_chats_and_history_isolation(
    test_settings: Settings,
    coach_caller: CallerContext,
    admin_caller: CallerContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """50 parallel new chats succeed without collision and other users get 404 on /history."""
    threads_store: dict[str, dict[str, Any]] = {}
    messages_store: dict[str, list[dict[str, Any]]] = {}

    @asynccontextmanager
    async def _fake_tx(pool: Any, caller: Any, **kwargs: Any) -> Any:
        yield _FakeConn()

    async def _get_thread(conn: Any, tid: str) -> dict[str, Any] | None:
        return threads_store.get(tid)

    async def _ensure_thread(
        conn: Any, *, thread_id: str, user_id: int, active_role: str, title: str | None = None
    ) -> None:
        threads_store.setdefault(
            thread_id,
            {"thread_id": thread_id, "user_id": user_id, "active_role": active_role, "title": title},
        )

    async def _append_msg(conn: Any, *, thread_id: str, user_id: int, role: str, content: str, **kwargs: Any) -> int:
        lst = messages_store.setdefault(thread_id, [])
        seq = len(lst) + 1
        lst.append(
            {
                "message_id": seq,
                "sequence": seq,
                "role": role,
                "content": content,
                "tool_events": [],
                "cards": [],
                "created_at": "2026-12-18T00:00:00Z",
            }
        )
        return seq

    async def _list_msgs(
        conn: Any,
        *,
        thread_id: str,
        user_id: int,
        limit: int = 30,
        before_cursor: str | None = None,
    ) -> tuple[list[dict[str, Any]], str | None, bool]:
        all_rows = messages_store.get(thread_id, [])
        if before_cursor is not None:
            cursor_seq = int(before_cursor)
            filtered = [r for r in all_rows if r["sequence"] < cursor_seq]
        else:
            filtered = list(all_rows)
        has_more = len(filtered) > limit
        page = filtered[-limit:] if limit > 0 else []
        next_cur = str(page[0]["sequence"]) if has_more and page else None
        return page, next_cur, has_more

    monkeypatch.setattr("app.api.routers.agent.rls_transaction", _fake_tx)
    monkeypatch.setattr("app.db.idempotency_repo.acquire_idempotency_key", lambda *a, **k: _async_val(("NEW", None)))
    monkeypatch.setattr("app.db.idempotency_repo.complete_idempotency_key", lambda *a, **k: _async_val(None))
    monkeypatch.setattr("app.db.conversation_repo.get_thread", _get_thread)
    monkeypatch.setattr("app.db.conversation_repo.ensure_thread", _ensure_thread)
    monkeypatch.setattr("app.db.conversation_repo.append_message", _append_msg)
    monkeypatch.setattr("app.db.conversation_repo.list_messages_paginated", _list_msgs)
    monkeypatch.setattr("app.db.hitl_repo.get_pending_hitl_for_thread", lambda *a, **k: _async_val(None))
    monkeypatch.setattr("app.db.bulk_repo.list_active_bulk_jobs_for_thread", lambda *a, **k: _async_val([]))

    app = create_app(test_settings)
    app.state.db = type("DB", (), {"app_pool": object(), "health_check": staticmethod(lambda: _async_val(True))})()
    app.state.orchestrator = AgentOrchestrator(
        db=app.state.db,
        llm_router=_BudgetLLM(),  # type: ignore[arg-type]
        mcp_client=_FakeMCPClient(),  # type: ignore[arg-type]
        settings=test_settings,
    )
    app.state.ready = True

    coach_tok, _ = create_access_token(coach_caller, test_settings)
    admin_tok, _ = create_access_token(admin_caller, test_settings)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:

        async def _send_one(idx: int) -> int:
            r = await client.post(
                "/api/agent/chat",
                headers={"Authorization": f"Bearer {coach_tok}", "Idempotency-Key": f"idem-p-{idx}"},
                json={"thread_id": f"parallel-thread-{idx}", "message": f"Hello {idx}"},
            )
            assert "event: done" in r.text
            return r.status_code

        statuses = await asyncio.gather(*[_send_one(i) for i in range(50)])
        assert all(s == 200 for s in statuses)
        assert len(threads_store) == 50

        # Another user requesting coach's thread gets 404 (not 403 leak)
        r_other = await client.get(
            "/api/agent/history?thread_id=parallel-thread-0",
            headers={"Authorization": f"Bearer {admin_tok}"},
        )
        assert r_other.status_code == 404

        # Missing thread returns empty 200
        r_empty = await client.get(
            "/api/agent/history?thread_id=nonexistent-new-uuid",
            headers={"Authorization": f"Bearer {coach_tok}"},
        )
        assert r_empty.status_code == 200
        assert r_empty.json()["messages"] == []

        # History pagination check for 5, 50, and 500 messages
        for total in (5, 50, 500):
            tid = f"hist-scale-{total}"
            threads_store[tid] = {"thread_id": tid, "user_id": coach_caller.user_id, "active_role": "COACH"}
            messages_store[tid] = [
                {"message_id": s, "sequence": s, "role": "user", "content": f"m-{s}", "tool_events": [], "cards": []}
                for s in range(1, total + 1)
            ]
            r_page = await client.get(
                f"/api/agent/history?thread_id={tid}",
                headers={"Authorization": f"Bearer {coach_tok}"},
            )
            assert r_page.status_code == 200
            body = r_page.json()
            assert len(body["messages"]) == min(50, total)
            assert body["has_more"] is (total > 50)


@pytest.mark.unit
async def test_20_concurrent_users_chat_load(
    test_settings: Settings,
    coach_caller: CallerContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """20 concurrent chat requests complete with 0 errors and low p95 overhead."""

    @asynccontextmanager
    async def _fake_tx(pool: Any, caller: Any, **kwargs: Any) -> Any:
        yield _FakeConn()

    monkeypatch.setattr("app.api.routers.agent.rls_transaction", _fake_tx)
    monkeypatch.setattr("app.db.idempotency_repo.acquire_idempotency_key", lambda *a, **k: _async_val(("NEW", None)))
    monkeypatch.setattr("app.db.idempotency_repo.complete_idempotency_key", lambda *a, **k: _async_val(None))
    monkeypatch.setattr("app.db.conversation_repo.get_thread", lambda *a, **k: _async_val(None))
    monkeypatch.setattr("app.db.conversation_repo.ensure_thread", lambda *a, **k: _async_val(None))
    monkeypatch.setattr(
        "app.db.conversation_repo.list_messages_paginated",
        lambda *a, **k: _async_val(([], None, False)),
    )
    monkeypatch.setattr("app.db.conversation_repo.append_message", lambda *a, **k: _async_val(1))
    monkeypatch.setattr("app.db.hitl_repo.get_pending_hitl_for_thread", lambda *a, **k: _async_val(None))
    monkeypatch.setattr("app.db.bulk_repo.list_active_bulk_jobs_for_thread", lambda *a, **k: _async_val([]))

    app = create_app(test_settings)
    app.state.db = type("DB", (), {"app_pool": object(), "health_check": staticmethod(lambda: _async_val(True))})()
    app.state.orchestrator = AgentOrchestrator(
        db=app.state.db,
        llm_router=_BudgetLLM(),  # type: ignore[arg-type]
        mcp_client=_FakeMCPClient(),  # type: ignore[arg-type]
        settings=test_settings,
    )
    app.state.ready = True

    tok, _ = create_access_token(coach_caller, test_settings)
    latencies: list[float] = []

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:

        async def _req(i: int) -> None:
            t0 = time.perf_counter()
            r = await client.post(
                "/api/agent/chat",
                headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": f"idem-load-{i}"},
                json={"thread_id": f"load-thread-{i}", "message": "Show active cohorts"},
            )
            latencies.append((time.perf_counter() - t0) * 1000.0)
            assert r.status_code == 200
            done_lines = [ln for ln in r.text.splitlines() if ln.startswith("data:") and '"thread_id"' in ln]
            assert len(done_lines) >= 1
            parsed = json.loads(done_lines[-1][5:].strip())
            assert parsed["thread_id"] == f"load-thread-{i}"

        await asyncio.gather(*[_req(i) for i in range(20)])

    latencies.sort()
    p95 = latencies[int(0.95 * len(latencies)) - 1]
    assert p95 < 2000.0


async def _async_val(val: Any) -> Any:
    return val


@pytest.mark.unit
async def test_client_disconnect_completes_in_background_and_reconnect_resumes(
    test_settings: Settings,
    coach_caller: CallerContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Detached background run completes on disconnect and reconnect resumes without 409."""
    from app.agents.run_manager import ChatRunManager

    @asynccontextmanager
    async def _fake_tx(pool: Any, caller: Any, **kwargs: Any) -> Any:
        yield _FakeConn()

    store: dict[str, dict[str, Any]] = {}
    appended_messages: list[str] = []

    async def _acq(conn: Any, *, key: str, request_hash: str, **kwargs: Any) -> tuple[str, Any]:
        if key not in store:
            store[key] = {"status": "IN_PROGRESS", "request_hash": request_hash, "stored_response": None}
            return "NEW", None
        existing = store[key]
        if existing["status"] == "COMPLETED":
            return "REPLAY", existing
        return "IN_PROGRESS", existing

    async def _complete(
        conn: Any, *, key: str, stored_response: dict[str, Any], failed: bool = False, **k: Any
    ) -> None:
        store[key]["status"] = "FAILED" if failed else "COMPLETED"
        store[key]["stored_response"] = stored_response

    async def _append(conn: Any, *, role: str, content: str, **kwargs: Any) -> int:
        if role == "assistant":
            appended_messages.append(content)
        return len(appended_messages)

    monkeypatch.setattr("app.api.routers.agent.rls_transaction", _fake_tx)
    monkeypatch.setattr("app.db.idempotency_repo.acquire_idempotency_key", _acq)
    monkeypatch.setattr("app.db.idempotency_repo.complete_idempotency_key", _complete)
    monkeypatch.setattr("app.db.conversation_repo.get_thread", lambda *a, **k: _async_val(None))
    monkeypatch.setattr("app.db.conversation_repo.ensure_thread", lambda *a, **k: _async_val(None))
    monkeypatch.setattr(
        "app.db.conversation_repo.list_messages_paginated",
        lambda *a, **k: _async_val(([], None, False)),
    )
    monkeypatch.setattr("app.db.conversation_repo.append_message", _append)
    monkeypatch.setattr("app.db.hitl_repo.get_pending_hitl_for_thread", lambda *a, **k: _async_val(None))
    monkeypatch.setattr("app.db.bulk_repo.list_active_bulk_jobs_for_thread", lambda *a, **k: _async_val([]))

    run_started = asyncio.Event()
    allow_finish = asyncio.Event()
    orch_calls = 0

    class _SlowOrch:
        llm = None

        async def run_turn(self, **kwargs: Any) -> dict[str, Any]:
            nonlocal orch_calls
            orch_calls += 1
            run_started.set()
            await allow_finish.wait()
            return {"final_response": "All 5 trainers created.", "tool_events": [], "cards": [], "pending_hitl": None}

    app = create_app(test_settings)
    app.state.db = type("DB", (), {"app_pool": object(), "health_check": staticmethod(lambda: _async_val(True))})()
    app.state.orchestrator = _SlowOrch()
    app.state.run_manager = ChatRunManager(retention_seconds=5.0)
    app.state.ready = True

    tok, _ = create_access_token(coach_caller, test_settings)
    headers = {"Authorization": f"Bearer {tok}", "Idempotency-Key": "idem-resume-1"}
    payload = {"thread_id": "t-resume-1", "message": "Add 5 trainers"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Start run #1 in background, simulating client disconnect mid-flight
        first_task = asyncio.create_task(client.post("/api/agent/chat", headers=headers, json=payload))
        await run_started.wait()
        first_task.cancel()
        with suppress(asyncio.CancelledError):
            await first_task

        # Re-attach WHILE still in-flight -> must NOT return 409; must receive full done after finish
        reconnect_task = asyncio.create_task(client.post("/api/agent/chat", headers=headers, json=payload))
        await asyncio.sleep(0.05)
        allow_finish.set()
        res_reattach = await reconnect_task
        assert res_reattach.status_code == 200
        assert "All 5 trainers created." in res_reattach.text
        assert "event: done" in res_reattach.text

        # Re-attach AFTER completion -> instant replay, orchestrator still called only ONCE
        res_replay = await client.post("/api/agent/chat", headers=headers, json=payload)
        assert res_replay.status_code == 200
        assert "All 5 trainers created." in res_replay.text
        assert orch_calls == 1
        assert appended_messages == ["All 5 trainers created."]


@pytest.mark.unit
async def test_savepoint_prevents_aborted_tx_on_unique_violation(
    admin_caller: CallerContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """UniqueViolation inside tool_create_trainer runs inside SAVEPOINT and returns CONFLICT."""
    from datetime import date

    from app.mcp_server.schemas import CreateTrainerInput, ToolErrorCode
    from app.mcp_server.trainer_tools import tool_create_trainer
    from psycopg import errors as pg_errors

    sp_entered = 0
    sp_exited = 0

    class _TxConn(_FakeConn):
        @asynccontextmanager
        async def transaction(self) -> Any:
            nonlocal sp_entered, sp_exited
            sp_entered += 1
            try:
                yield
            finally:
                sp_exited += 1

    async def _dup_user(*args: Any, **kwargs: Any) -> dict[str, Any]:
        raise pg_errors.UniqueViolation("duplicate key value violates unique constraint")

    monkeypatch.setattr("app.db.user_repo.create_user_row", _dup_user)

    res = await tool_create_trainer(
        _TxConn(),  # type: ignore[arg-type]
        admin_caller,
        CreateTrainerInput(
            name="Aryan",
            email="aryan@cognizant.com",
            password="Password@123",
            skill_set="Java, Spring Boot",
            experience_years=3,
            available_from=date(2026, 12, 20),
            available_till=date(2027, 6, 20),
            max_workload=5,
        ),
    )
    assert res.ok is False
    assert res.error is not None
    assert res.error.code == ToolErrorCode.CONFLICT
    assert "already exists" in res.error.message
    assert sp_entered == 1
    assert sp_exited == 1

"""Simulated email, sync log, conversation history, and workload reconciliation repos."""

from __future__ import annotations

from typing import Any

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb


async def insert_simulated_email(
    conn: AsyncConnection[Any],
    *,
    sender_user_id: int | None,
    sender_email: str,
    recipient_coach_user_id: int,
    subject: str,
    body: str,
) -> dict[str, Any]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            INSERT INTO chatbot.simulated_email (
                sender_user_id, sender_email, recipient_coach_user_id, subject, body
            )
            VALUES (%s, %s, %s, %s, %s)
            RETURNING *
            """,
            (sender_user_id, sender_email.strip(), recipient_coach_user_id, subject.strip(), body),
        )
        row = await cur.fetchone()
        assert row is not None
        return dict(row)


async def list_coach_inbox(
    conn: AsyncConnection[Any],
    coach_user_id: int,
    *,
    limit: int = 50,
    offset: int = 0,
) -> list[dict[str, Any]]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT e.email_id, e.sender_user_id, e.sender_email,
                   e.recipient_coach_user_id, e.subject, e.body, e.received_at,
                   s.sync_log_id, s.outcome, s.cohort_id, s.cohort_code,
                   s.fingerprint, s.details, s.processed_at
            FROM chatbot.simulated_email e
            LEFT JOIN chatbot.email_cohort_sync_log s ON s.email_id = e.email_id
            WHERE e.recipient_coach_user_id = %s
            ORDER BY e.received_at DESC, e.email_id DESC
            LIMIT %s OFFSET %s
            """,
            (coach_user_id, limit, offset),
        )
        return list(await cur.fetchall())


async def list_coach_inbox_paginated(
    conn: AsyncConnection[Any],
    coach_user_id: int,
    *,
    limit: int = 20,
    before_id: int | None = None,
) -> tuple[list[dict[str, Any]], int | None, bool]:
    async with conn.cursor() as cur:
        if before_id is not None:
            await cur.execute(
                """
                SELECT e.email_id, e.sender_user_id, e.sender_email,
                       e.recipient_coach_user_id, e.subject, e.body, e.received_at,
                       s.sync_log_id, s.outcome, s.cohort_id, s.cohort_code,
                       s.fingerprint, s.details, s.processed_at
                FROM chatbot.simulated_email e
                LEFT JOIN chatbot.email_cohort_sync_log s ON s.email_id = e.email_id
                WHERE e.recipient_coach_user_id = %s AND e.email_id < %s
                ORDER BY e.email_id DESC
                LIMIT %s
                """,
                (coach_user_id, before_id, limit + 1),
            )
        else:
            await cur.execute(
                """
                SELECT e.email_id, e.sender_user_id, e.sender_email,
                       e.recipient_coach_user_id, e.subject, e.body, e.received_at,
                       s.sync_log_id, s.outcome, s.cohort_id, s.cohort_code,
                       s.fingerprint, s.details, s.processed_at
                FROM chatbot.simulated_email e
                LEFT JOIN chatbot.email_cohort_sync_log s ON s.email_id = e.email_id
                WHERE e.recipient_coach_user_id = %s
                ORDER BY e.email_id DESC
                LIMIT %s
                """,
                (coach_user_id, limit + 1),
            )
        rows = [dict(r) for r in await cur.fetchall()]
    has_more = len(rows) > limit
    items = rows[:limit]
    next_id = int(items[-1]["email_id"]) if has_more and items else None
    return items, next_id, has_more


async def list_unprocessed_emails(
    conn: AsyncConnection[Any],
    coach_user_id: int,
) -> list[dict[str, Any]]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT e.*
            FROM chatbot.simulated_email e
            LEFT JOIN chatbot.email_cohort_sync_log s ON s.email_id = e.email_id
            WHERE e.recipient_coach_user_id = %s
              AND s.email_id IS NULL
            ORDER BY e.received_at ASC, e.email_id ASC
            """,
            (coach_user_id,),
        )
        return list(await cur.fetchall())


async def check_duplicate_cohort(
    conn: AsyncConnection[Any],
    *,
    email_id: int | None,
    cohort_code: str | None,
    fingerprint: str | None,
) -> dict[str, Any]:
    async with conn.cursor() as cur:
        if email_id is not None:
            await cur.execute(
                "SELECT outcome, cohort_code FROM chatbot.email_cohort_sync_log WHERE email_id = %s",
                (email_id,),
            )
            by_email = await cur.fetchone()
            if by_email is not None:
                return {"is_duplicate": True, "reason": "email_already_processed", "match": by_email}

        if cohort_code:
            await cur.execute(
                "SELECT cohort_id, cohort_code FROM public.cohort "
                "WHERE LOWER(cohort_code) = LOWER(%s) AND deleted_at IS NULL",
                (cohort_code.strip(),),
            )
            by_code = await cur.fetchone()
            if by_code is not None:
                return {"is_duplicate": True, "reason": "cohort_code_exists", "match": by_code}

        if fingerprint:
            await cur.execute(
                """
                SELECT sync_log_id, cohort_code
                FROM chatbot.email_cohort_sync_log
                WHERE fingerprint = %s AND outcome = 'CREATED'
                """,
                (fingerprint,),
            )
            by_fp = await cur.fetchone()
            if by_fp is not None:
                return {"is_duplicate": True, "reason": "fingerprint_exists", "match": by_fp}

    return {"is_duplicate": False, "reason": None, "match": None}


async def insert_sync_log(
    conn: AsyncConnection[Any],
    *,
    email_id: int,
    coach_user_id: int,
    cohort_id: int | None,
    cohort_code: str | None,
    fingerprint: str | None,
    outcome: str,
    details: dict[str, Any],
) -> dict[str, Any]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            INSERT INTO chatbot.email_cohort_sync_log (
                email_id, coach_user_id, cohort_id, cohort_code, fingerprint, outcome, details
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING *
            """,
            (email_id, coach_user_id, cohort_id, cohort_code, fingerprint, outcome, Jsonb(details)),
        )
        row = await cur.fetchone()
        assert row is not None
        return dict(row)


async def acquire_coach_sync_lock(
    conn: AsyncConnection[Any],
    coach_user_id: int,
    request_id: str,
) -> bool:
    """Acquire non-blocking transaction advisory lock + lock row for a Coach sync run."""
    async with conn.cursor() as cur:
        await cur.execute("SELECT pg_try_advisory_xact_lock(%s, %s) AS locked", (9401, coach_user_id))
        row = await cur.fetchone()
        if not row or not row["locked"]:
            return False
        await cur.execute(
            """
            INSERT INTO chatbot.sync_run_lock (coach_user_id, locked_at, locked_by_request_id)
            VALUES (%s, NOW(), %s)
            ON CONFLICT (coach_user_id) DO UPDATE
            SET locked_at = NOW(), locked_by_request_id = EXCLUDED.locked_by_request_id
            """,
            (coach_user_id, request_id),
        )
        return True

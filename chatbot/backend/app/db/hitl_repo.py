"""HITL confirmation request repository with payload hash, snapshot, and reload hydration."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb


async def create_hitl_request(
    conn: AsyncConnection[Any],
    *,
    thread_id: str,
    user_id: int,
    actor_role: str,
    action_name: str,
    tool_name: str,
    tool_args: dict[str, Any],
    target_ids: list[str],
    consequence_summary: str,
    expires_at: datetime,
    payload_hash: str | None = None,
    snapshot_id: str | None = None,
    preview_rows: list[dict[str, Any]] | None = None,
    warnings: list[str] | None = None,
    total_count: int | None = None,
    filter_summary: str | None = None,
    bulk_job_id: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            INSERT INTO chatbot.hitl_request (
                thread_id, user_id, actor_role, action_name, tool_name,
                tool_args, target_ids, consequence_summary, status, expires_at,
                payload_hash, snapshot_id, preview_rows, warnings,
                total_count, filter_summary, bulk_job_id, metadata
            )
            VALUES (
                %s, %s, %s, %s, %s,
                %s, %s, %s, 'PENDING', %s,
                %s, %s::uuid, %s, %s,
                %s, %s, %s::uuid, %s
            )
            RETURNING *
            """,
            (
                thread_id,
                user_id,
                actor_role,
                action_name,
                tool_name,
                Jsonb(tool_args),
                Jsonb(target_ids),
                consequence_summary,
                expires_at,
                payload_hash,
                snapshot_id,
                Jsonb(preview_rows or []),
                Jsonb(warnings or []),
                total_count,
                filter_summary,
                bulk_job_id,
                Jsonb(metadata or {}),
            ),
        )
        row = await cur.fetchone()
        assert row is not None
        return dict(row)


async def get_hitl_for_update(conn: AsyncConnection[Any], hitl_id: str) -> dict[str, Any] | None:
    async with conn.cursor() as cur:
        await cur.execute(
            "SELECT * FROM chatbot.hitl_request WHERE hitl_id = %s::uuid FOR UPDATE",
            (hitl_id,),
        )
        row = await cur.fetchone()
        return dict(row) if row else None


async def update_hitl_decision(
    conn: AsyncConnection[Any],
    hitl_id: str,
    *,
    status: str,
    decision_result: dict[str, Any],
    bulk_job_id: str | None = None,
) -> dict[str, Any]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            UPDATE chatbot.hitl_request
            SET status = %s,
                decision_result = %s,
                bulk_job_id = COALESCE(%s::uuid, bulk_job_id),
                decided_at = COALESCE(decided_at, NOW())
            WHERE hitl_id = %s::uuid
            RETURNING *
            """,
            (status, Jsonb(decision_result), bulk_job_id, hitl_id),
        )
        row = await cur.fetchone()
        assert row is not None
        return dict(row)


async def get_pending_hitl_for_thread(
    conn: AsyncConnection[Any],
    *,
    thread_id: str,
    user_id: int,
) -> dict[str, Any] | None:
    """Return the latest unexpired PENDING HITL request for (user_id, thread_id), if any."""
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT *
            FROM chatbot.hitl_request
            WHERE thread_id = %s
              AND user_id = %s
              AND status = 'PENDING'
              AND expires_at > NOW()
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (thread_id, user_id),
        )
        row = await cur.fetchone()
        return dict(row) if row else None


async def list_pending_hitls_for_thread(
    conn: AsyncConnection[Any],
    *,
    thread_id: str,
    user_id: int,
) -> list[dict[str, Any]]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT *
            FROM chatbot.hitl_request
            WHERE thread_id = %s
              AND user_id = %s
              AND status = 'PENDING'
              AND expires_at > NOW()
            ORDER BY created_at DESC
            """,
            (thread_id, user_id),
        )
        return [dict(r) for r in await cur.fetchall()]


async def supersede_pending_hitls(
    conn: AsyncConnection[Any],
    *,
    thread_id: str,
    user_id: int,
    exclude_hitl_id: str | None = None,
) -> int:
    """Mark prior PENDING HITL cards in this thread as SUPERSEDED when a new message or card arrives."""
    async with conn.cursor() as cur:
        if exclude_hitl_id:
            await cur.execute(
                """
                UPDATE chatbot.hitl_request
                SET status = 'SUPERSEDED',
                    decided_at = COALESCE(decided_at, NOW()),
                    decision_result = COALESCE(decision_result, '{"message":"Superseded by a newer request."}'::jsonb)
                WHERE thread_id = %s
                  AND user_id = %s
                  AND status = 'PENDING'
                  AND hitl_id <> %s::uuid
                """,
                (thread_id, user_id, exclude_hitl_id),
            )
        else:
            await cur.execute(
                """
                UPDATE chatbot.hitl_request
                SET status = 'SUPERSEDED',
                    decided_at = COALESCE(decided_at, NOW()),
                    decision_result = COALESCE(decision_result, '{"message":"Superseded by a newer request."}'::jsonb)
                WHERE thread_id = %s
                  AND user_id = %s
                  AND status = 'PENDING'
                """,
                (thread_id, user_id),
            )
        return cur.rowcount


async def expire_stale_hitls(conn: AsyncConnection[Any]) -> int:
    """Mark any PENDING HITL card past expires_at as EXPIRED."""
    async with conn.cursor() as cur:
        await cur.execute(
            """
            UPDATE chatbot.hitl_request
            SET status = 'EXPIRED',
                decided_at = COALESCE(decided_at, NOW()),
                decision_result = COALESCE(decision_result, '{"message":"Confirmation request expired."}'::jsonb)
            WHERE status = 'PENDING'
              AND expires_at <= NOW()
            """
        )
        return cur.rowcount


async def get_hitls_by_ids(
    conn: AsyncConnection[Any],
    hitl_ids: list[str],
    *,
    user_id: int,
) -> dict[str, dict[str, Any]]:
    unique_ids = sorted({h for h in hitl_ids if h})
    if not unique_ids:
        return {}
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT *
            FROM chatbot.hitl_request
            WHERE hitl_id = ANY(%s::uuid[])
              AND user_id = %s
            """,
            (unique_ids, user_id),
        )
        return {str(r["hitl_id"]): dict(r) for r in await cur.fetchall()}


def serialize_hitl_card(row: dict[str, Any]) -> dict[str, Any]:
    """Build the frontend HITLRequest card payload directly from a stored DB row."""
    tool_name = str(row.get("tool_name") or "")
    raw_args = row.get("tool_args")
    tool_args: dict[str, Any] = raw_args if isinstance(raw_args, dict) else {}
    expires_at = row.get("expires_at")
    decided_at = row.get("decided_at")
    snapshot_id = str(row["snapshot_id"]) if row.get("snapshot_id") else None
    destructive = tool_name in {
        "delete_cohort",
        "delete_cohorts",
        "delete_trainer",
        "delete_user",
        "change_cohort_status",
    } or (tool_name == "propose_bulk_change" and str(tool_args.get("operation", "")) in {"soft_delete", "hard_delete"})
    expires_str = (
        expires_at.isoformat() if expires_at is not None and hasattr(expires_at, "isoformat") else str(expires_at or "")
    )
    decided_str = decided_at.isoformat() if decided_at is not None and hasattr(decided_at, "isoformat") else None
    raw_meta = row.get("metadata")
    metadata: dict[str, Any] = dict(raw_meta) if isinstance(raw_meta, dict) else {}
    raw_dec = row.get("decision_result")
    decision_res: dict[str, Any] = dict(raw_dec) if isinstance(raw_dec, dict) else {}
    if decision_res.get("error"):
        err_obj = decision_res["error"]
        if isinstance(err_obj, dict):
            metadata.setdefault("error_message", err_obj.get("message"))
            details = err_obj.get("details")
            if isinstance(details, dict):
                metadata.setdefault("reason_code", details.get("reason_code") or err_obj.get("code"))
                metadata.setdefault("failed_step", details.get("failed_step") or tool_name)
    elif decision_res.get("reason_code"):
        metadata.setdefault("reason_code", decision_res.get("reason_code"))
        metadata.setdefault("failed_step", decision_res.get("failed_step") or tool_name)
    payload: dict[str, Any] = {
        "hitl_id": str(row.get("hitl_id") or ""),
        "thread_id": str(row.get("thread_id") or ""),
        "action_name": str(row.get("action_name") or tool_name),
        "tool_name": tool_name,
        "target_ids": list(row.get("target_ids") or []),
        "consequence_summary": str(row.get("consequence_summary") or ""),
        "warnings": list(row.get("warnings") or []),
        "preview_rows": list(row.get("preview_rows") or []),
        "status": str(row.get("status") or "PENDING"),
        "expires_at": expires_str,
        "destructive": destructive,
        "decided_at": decided_str,
        "payload_hash": row.get("payload_hash"),
        "snapshot_id": snapshot_id,
        "total_count": row.get("total_count"),
        "filter_summary": row.get("filter_summary"),
        "bulk_job_id": str(row["bulk_job_id"]) if row.get("bulk_job_id") else None,
        "metadata": metadata,
    }
    if metadata.get("scope_total_count") is not None:
        payload["scope_total_count"] = metadata["scope_total_count"]
    if metadata.get("valid_count") is not None:
        payload["valid_count"] = metadata["valid_count"]
    if metadata.get("invalid_count") is not None:
        payload["invalid_count"] = metadata["invalid_count"]
    if metadata.get("invalid_rows"):
        payload["invalid_rows"] = metadata["invalid_rows"]
    if metadata.get("requested_name"):
        payload["requested_name"] = metadata["requested_name"]
    if metadata.get("matched_name"):
        payload["matched_name"] = metadata["matched_name"]
    if metadata.get("requires_second_click"):
        payload["requires_second_click"] = True
    if metadata.get("linked_user"):
        payload["linked_user"] = metadata["linked_user"]
    if metadata.get("linked_trainer"):
        payload["linked_trainer"] = metadata["linked_trainer"]
    if metadata.get("reason_code"):
        payload["reason_code"] = metadata["reason_code"]
    if metadata.get("failed_step"):
        payload["failed_step"] = metadata["failed_step"]
    if metadata.get("error_message"):
        payload["error_message"] = metadata["error_message"]
    if metadata.get("staged_operation"):
        payload["staged_operation"] = metadata["staged_operation"]
    if snapshot_id:
        payload["view_all_url"] = f"/api/agent/snapshots/{snapshot_id}/rows"
    return payload

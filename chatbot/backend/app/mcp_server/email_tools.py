"""Email intake MCP tools for list, duplicate check, sync outcome, and Admin compose."""

from __future__ import annotations

from typing import Any

from psycopg import AsyncConnection
from psycopg import errors as pg_errors

from app.auth.models import CallerContext, Role
from app.db import email_repo, user_repo
from app.db.transactions import savepoint
from app.mcp_server.schemas import (
    CheckDuplicateCohortInput,
    ListUnprocessedEmailsInput,
    RecordSyncOutcomeInput,
    SendSimulatedEmailInput,
    ToolErrorCode,
    ToolErrorModel,
    ToolExecutionResult,
)
from app.mcp_server.tx_helpers import serialize_row


async def tool_list_unprocessed_emails(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: ListUnprocessedEmailsInput,
) -> ToolExecutionResult:
    if caller.role != Role.COACH:
        return ToolExecutionResult(
            ok=False,
            tool_name="list_unprocessed_emails",
            error=ToolErrorModel(code=ToolErrorCode.FORBIDDEN, message="Only COACH can list unprocessed intake emails"),
        )
    rows = await email_repo.list_unprocessed_emails(conn, caller.user_id)
    items = [serialize_row(r) for r in rows]
    return ToolExecutionResult(
        ok=True,
        tool_name="list_unprocessed_emails",
        data={"count": len(items), "emails": items},
    )


async def tool_check_duplicate_cohort(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: CheckDuplicateCohortInput,
) -> ToolExecutionResult:
    if caller.role not in {Role.COACH, Role.ADMIN}:
        return ToolExecutionResult(
            ok=False,
            tool_name="check_duplicate_cohort",
            error=ToolErrorModel(code=ToolErrorCode.FORBIDDEN, message="Role cannot check duplicate cohorts"),
        )
    res = await email_repo.check_duplicate_cohort(
        conn,
        email_id=args.email_id,
        cohort_code=args.cohort_code,
        fingerprint=args.fingerprint,
    )
    match_data = serialize_row(res["match"]) if isinstance(res.get("match"), dict) else res.get("match")
    return ToolExecutionResult(
        ok=True,
        tool_name="check_duplicate_cohort",
        data={
            "is_duplicate": bool(res["is_duplicate"]),
            "reason": res["reason"],
            "match": match_data,
        },
    )


async def tool_record_sync_outcome(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: RecordSyncOutcomeInput,
) -> ToolExecutionResult:
    if caller.role != Role.COACH:
        return ToolExecutionResult(
            ok=False,
            tool_name="record_sync_outcome",
            error=ToolErrorModel(code=ToolErrorCode.FORBIDDEN, message="Only COACH can record email sync outcomes"),
        )
    try:
        async with savepoint(conn):
            row = await email_repo.insert_sync_log(
                conn,
                email_id=args.email_id,
                coach_user_id=caller.user_id,
                cohort_id=args.cohort_id,
                cohort_code=args.cohort_code,
                fingerprint=args.fingerprint,
                outcome=args.outcome,
                details=args.details,
            )
    except pg_errors.UniqueViolation:
        return ToolExecutionResult(
            ok=False,
            tool_name="record_sync_outcome",
            error=ToolErrorModel(
                code=ToolErrorCode.CONFLICT,
                message="Email or cohort already recorded in sync log",
            ),
        )
    return ToolExecutionResult(
        ok=True,
        tool_name="record_sync_outcome",
        data={"sync_log": serialize_row(row)},
    )


async def tool_send_simulated_email(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: SendSimulatedEmailInput,
) -> ToolExecutionResult:
    if caller.role != Role.ADMIN:
        return ToolExecutionResult(
            ok=False,
            tool_name="send_simulated_email",
            error=ToolErrorModel(code=ToolErrorCode.FORBIDDEN, message="Only ADMIN can send simulated intake emails"),
        )
    recipient = await user_repo.get_user_by_id(conn, args.recipient_coach_user_id)
    if recipient is None:
        return ToolExecutionResult(
            ok=False,
            tool_name="send_simulated_email",
            error=ToolErrorModel(code=ToolErrorCode.NOT_FOUND, message="Recipient user not found"),
        )
    roles = await user_repo.get_user_roles(conn, int(recipient["user_id"]), str(recipient["role"]))
    if Role.COACH not in roles:
        return ToolExecutionResult(
            ok=False,
            tool_name="send_simulated_email",
            error=ToolErrorModel(code=ToolErrorCode.VALIDATION_ERROR, message="Recipient must hold COACH role"),
        )
    email_row = await email_repo.insert_simulated_email(
        conn,
        sender_user_id=caller.user_id,
        sender_email=caller.email,
        recipient_coach_user_id=int(recipient["user_id"]),
        subject=args.subject,
        body=args.body,
    )
    return ToolExecutionResult(
        ok=True,
        tool_name="send_simulated_email",
        data={"email": serialize_row(email_row)},
    )

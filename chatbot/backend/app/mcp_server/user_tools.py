"""Admin-only user management & coach selector MCP tools (never expose hashes; last-Admin protected)."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from psycopg import AsyncConnection
from psycopg import errors as pg_errors

from app.auth.jwt_service import hash_token
from app.auth.models import CallerContext, Role
from app.auth.passwords import hash_password
from app.db import user_repo
from app.db.transactions import savepoint
from app.mcp_server.schemas import (
    CreateUserInput,
    DeleteUserInput,
    ListCoachesInput,
    ListUsersInput,
    ResetUserPasswordInput,
    ToolErrorCode,
    ToolErrorModel,
    ToolExecutionResult,
    UpdateUserInput,
)
from app.mcp_server.tx_helpers import serialize_row


async def tool_list_coaches(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: ListCoachesInput,
) -> ToolExecutionResult:
    if caller.role not in {Role.ADMIN, Role.COACH}:
        return ToolExecutionResult(
            ok=False,
            tool_name="list_coaches",
            error=ToolErrorModel(code=ToolErrorCode.FORBIDDEN, message="Only ADMIN or COACH can list coaches"),
        )
    rows = await user_repo.list_active_coaches_with_counts(conn, query=args.query, limit=args.limit, offset=args.offset)
    items = [serialize_row(r) for r in rows]
    cards = [{"type": "coach_selector", "coaches": items}] if items else []
    return ToolExecutionResult(
        ok=True,
        tool_name="list_coaches",
        data={"count": len(items), "coaches": items},
        cards=cards,
    )


async def tool_list_users(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: ListUsersInput,
) -> ToolExecutionResult:
    if caller.role != Role.ADMIN:
        return ToolExecutionResult(
            ok=False,
            tool_name="list_users",
            error=ToolErrorModel(code=ToolErrorCode.FORBIDDEN, message="Only ADMIN can list users"),
        )
    rows = await user_repo.list_users_paginated(
        conn, query=args.query, role=args.role, limit=args.limit, offset=args.offset
    )
    items = [serialize_row(r) for r in rows]
    return ToolExecutionResult(ok=True, tool_name="list_users", data={"count": len(items), "users": items})


async def tool_create_user(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: CreateUserInput,
) -> ToolExecutionResult:
    if caller.role != Role.ADMIN:
        return ToolExecutionResult(
            ok=False,
            tool_name="create_user",
            error=ToolErrorModel(code=ToolErrorCode.FORBIDDEN, message="Only ADMIN can create users"),
        )
    invite_mode = not args.password
    pw_hash = hash_password(args.password if args.password else secrets.token_urlsafe(24))
    try:
        async with savepoint(conn):
            created = await user_repo.create_user_row(
                conn,
                name=args.name,
                email=args.email,
                password_hash=pw_hash,
                role=args.role,
                updated_by=caller.user_id,
            )
    except pg_errors.UniqueViolation:
        return ToolExecutionResult(
            ok=False,
            tool_name="create_user",
            error=ToolErrorModel(code=ToolErrorCode.CONFLICT, message=f"Email '{args.email}' already exists"),
        )
    invite_expires_at: str | None = None
    if invite_mode:
        raw_token = secrets.token_urlsafe(32)
        exp = datetime.now(UTC) + timedelta(hours=24)
        await user_repo.create_password_reset_token(
            conn,
            user_id=int(created["user_id"]),
            token_hash=hash_token(raw_token),
            kind="INVITE",
            expires_at=exp,
            created_by=caller.user_id,
        )
        await user_repo.set_user_invite_status(conn, int(created["user_id"]), "INVITED")
        created["invite_status"] = "INVITED"
        invite_expires_at = exp.isoformat()
    return ToolExecutionResult(
        ok=True,
        tool_name="create_user",
        data={
            "user": serialize_row(created),
            "invite_status": "INVITED" if invite_mode else "ACTIVE",
            "invite_expires_at": invite_expires_at,
        },
    )


async def tool_update_user(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: UpdateUserInput,
) -> ToolExecutionResult:
    if caller.role != Role.ADMIN:
        return ToolExecutionResult(
            ok=False,
            tool_name="update_user",
            error=ToolErrorModel(code=ToolErrorCode.FORBIDDEN, message="Only ADMIN can update users"),
        )
    existing = await user_repo.get_user_by_id(conn, args.user_id)
    if existing is None:
        return ToolExecutionResult(
            ok=False,
            tool_name="update_user",
            error=ToolErrorModel(code=ToolErrorCode.NOT_FOUND, message=f"User #{args.user_id} not found"),
        )

    current_role = str(existing["role"]).upper()
    if args.role is not None and args.role != current_role:
        if args.user_id == caller.user_id:
            return ToolExecutionResult(
                ok=False,
                tool_name="update_user",
                error=ToolErrorModel(
                    code=ToolErrorCode.VALIDATION_ERROR,
                    message="You cannot demote or change your own active Admin account role.",
                ),
            )
        if current_role == "ADMIN" and args.role != "ADMIN":
            admin_cnt = await user_repo.count_admin_users(conn)
            if admin_cnt <= 1:
                return ToolExecutionResult(
                    ok=False,
                    tool_name="update_user",
                    error=ToolErrorModel(
                        code=ToolErrorCode.VALIDATION_ERROR,
                        message="Cannot demote the last remaining Admin account.",
                    ),
                )

    if args.active is False:
        if args.user_id == caller.user_id:
            return ToolExecutionResult(
                ok=False,
                tool_name="update_user",
                error=ToolErrorModel(
                    code=ToolErrorCode.VALIDATION_ERROR,
                    message="You cannot deactivate your own active Admin account.",
                ),
            )
        if current_role == "ADMIN":
            admin_cnt = await user_repo.count_admin_users(conn)
            if admin_cnt <= 1:
                return ToolExecutionResult(
                    ok=False,
                    tool_name="update_user",
                    error=ToolErrorModel(
                        code=ToolErrorCode.VALIDATION_ERROR,
                        message="Cannot deactivate the last remaining Admin account.",
                    ),
                )

    if (
        args.email is not None
        and args.email.strip().lower() != str(existing["email"]).strip().lower()
        and not args.confirm_email_change
    ):
        return ToolExecutionResult(
            ok=False,
            tool_name="update_user",
            error=ToolErrorModel(
                code=ToolErrorCode.VALIDATION_ERROR,
                message="Changing a user's email requires explicit confirmation (confirm_email_change=true).",
            ),
        )

    try:
        async with savepoint(conn):
            updated = await user_repo.update_user_fields(
                conn,
                args.user_id,
                name=args.name,
                email=args.email,
                role=args.role,
                updated_by=caller.user_id,
            )
            if args.active is not None:
                updated = await user_repo.set_user_active(
                    conn, args.user_id, active=args.active, updated_by=caller.user_id
                )
    except pg_errors.UniqueViolation:
        return ToolExecutionResult(
            ok=False,
            tool_name="update_user",
            error=ToolErrorModel(code=ToolErrorCode.CONFLICT, message=f"Email '{args.email}' already exists"),
        )

    # Immediately revoke all sessions on deactivation or role change (Section 12.2)
    if args.active is False or (args.role is not None and args.role != current_role):
        await user_repo.revoke_user_refresh_tokens(conn, args.user_id)

    return ToolExecutionResult(ok=True, tool_name="update_user", data={"user": serialize_row(updated or existing)})


async def tool_delete_user(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: DeleteUserInput,
) -> ToolExecutionResult:
    if caller.role != Role.ADMIN:
        return ToolExecutionResult(
            ok=False,
            tool_name="delete_user",
            error=ToolErrorModel(code=ToolErrorCode.FORBIDDEN, message="Only ADMIN can delete users"),
        )
    if args.user_id == caller.user_id:
        return ToolExecutionResult(
            ok=False,
            tool_name="delete_user",
            error=ToolErrorModel(code=ToolErrorCode.VALIDATION_ERROR, message="You cannot delete your own account."),
        )
    existing = await user_repo.get_user_by_id(conn, args.user_id)
    if existing is None:
        return ToolExecutionResult(
            ok=False,
            tool_name="delete_user",
            error=ToolErrorModel(code=ToolErrorCode.NOT_FOUND, message=f"User #{args.user_id} not found"),
        )
    if str(existing["role"]).upper() == "ADMIN":
        admin_cnt = await user_repo.count_admin_users(conn)
        if admin_cnt <= 1:
            return ToolExecutionResult(
                ok=False,
                tool_name="delete_user",
                error=ToolErrorModel(
                    code=ToolErrorCode.VALIDATION_ERROR,
                    message="Cannot delete the last remaining Admin account.",
                ),
            )
    try:
        summary = await user_repo.execute_safe_user_delete(
            conn,
            target_user_id=args.user_id,
            actor_user_id=caller.user_id,
            delete_chat_history=True,
            cohort_reassignments={},
            soft_delete_linked_trainer=args.include_linked_trainer,
        )
    except pg_errors.ForeignKeyViolation as exc:
        return ToolExecutionResult(
            ok=False,
            tool_name="delete_user",
            error=ToolErrorModel(
                code=ToolErrorCode.CONFLICT,
                message="User cannot be deleted because another record still references it.",
                details={
                    "reason_code": "FOREIGN_KEY_VIOLATION",
                    "failed_step": "delete_user",
                    "constraint": getattr(exc.diag, "constraint_name", None),
                },
            ),
        )
    except ValueError as exc:
        return ToolExecutionResult(
            ok=False,
            tool_name="delete_user",
            error=ToolErrorModel(
                code=ToolErrorCode.CONFLICT,
                message=str(exc),
                details={"reason_code": "DELETE_BLOCKED", "failed_step": "delete_user"},
            ),
        )
    except RuntimeError as exc:
        return ToolExecutionResult(
            ok=False,
            tool_name="delete_user",
            error=ToolErrorModel(
                code=ToolErrorCode.INTERNAL,
                message=str(exc),
                details={"reason_code": "ORPHAN_CHECK_FAILED", "failed_step": "orphan_check"},
            ),
        )
    return ToolExecutionResult(
        ok=True,
        tool_name="delete_user",
        data={"deleted": True, "user_id": args.user_id, "email": existing["email"], "summary": summary},
    )


async def tool_reset_user_password(
    conn: AsyncConnection[dict[str, Any]],
    caller: CallerContext,
    args: ResetUserPasswordInput,
) -> ToolExecutionResult:
    if caller.role != Role.ADMIN:
        return ToolExecutionResult(
            ok=False,
            tool_name="reset_user_password",
            error=ToolErrorModel(code=ToolErrorCode.FORBIDDEN, message="Only ADMIN can reset user passwords"),
        )
    existing = await user_repo.get_user_by_id(conn, args.user_id)
    if existing is None:
        return ToolExecutionResult(
            ok=False,
            tool_name="reset_user_password",
            error=ToolErrorModel(code=ToolErrorCode.NOT_FOUND, message=f"User #{args.user_id} not found"),
        )
    if args.new_password:
        pw_hash = hash_password(args.new_password)
        ok = await user_repo.reset_user_password(
            conn, user_id=args.user_id, bcrypt_hash=pw_hash, updated_by=caller.user_id
        )
        return ToolExecutionResult(
            ok=ok,
            tool_name="reset_user_password",
            data={"user_id": args.user_id, "email": existing["email"], "password_reset": ok},
        )
    now = datetime.now(UTC)
    exp = now + timedelta(minutes=30)
    raw_token = secrets.token_urlsafe(32)
    await user_repo.create_password_reset_token(
        conn,
        user_id=args.user_id,
        token_hash=hash_token(raw_token),
        kind="RESET",
        expires_at=exp,
        created_by=caller.user_id,
    )
    return ToolExecutionResult(
        ok=True,
        tool_name="reset_user_password",
        data={
            "user_id": args.user_id,
            "email": existing["email"],
            "reset_link_sent": True,
            "sent_at": now.isoformat(),
            "expires_at": exp.isoformat(),
            "message": f"Reset link sent at {now.strftime('%H:%M')} UTC",
        },
    )

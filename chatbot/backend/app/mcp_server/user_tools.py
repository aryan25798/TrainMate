"""Admin-only user management MCP tools (never expose password hashes; self/last-Admin protected)."""

from __future__ import annotations

from typing import Any

from psycopg import AsyncConnection
from psycopg import errors as pg_errors

from app.auth.models import CallerContext, Role
from app.auth.passwords import hash_password
from app.db import user_repo
from app.db.transactions import savepoint
from app.mcp_server.schemas import (
    CreateUserInput,
    DeleteUserInput,
    ListUsersInput,
    ResetUserPasswordInput,
    ToolErrorCode,
    ToolErrorModel,
    ToolExecutionResult,
    UpdateUserInput,
)
from app.mcp_server.tx_helpers import serialize_row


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
    pw_hash = hash_password(args.password)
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
    return ToolExecutionResult(ok=True, tool_name="create_user", data={"user": serialize_row(created)})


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
    except pg_errors.UniqueViolation:
        return ToolExecutionResult(
            ok=False,
            tool_name="update_user",
            error=ToolErrorModel(code=ToolErrorCode.CONFLICT, message=f"Email '{args.email}' already exists"),
        )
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
    deleted = await user_repo.delete_user_row(conn, args.user_id)
    return ToolExecutionResult(
        ok=deleted,
        tool_name="delete_user",
        data={"deleted": deleted, "user_id": args.user_id, "email": existing["email"]},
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
    pw_hash = hash_password(args.new_password)
    ok = await user_repo.reset_user_password(conn, user_id=args.user_id, bcrypt_hash=pw_hash, updated_by=caller.user_id)
    return ToolExecutionResult(
        ok=ok,
        tool_name="reset_user_password",
        data={"user_id": args.user_id, "email": existing["email"], "password_reset": ok},
    )

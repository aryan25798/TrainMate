"""User, role-grant, and refresh-token repository (parameterized SQL only)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from psycopg import AsyncConnection

from app.auth.models import Role


async def find_users_by_identifier(conn: AsyncConnection[Any], identifier: str) -> list[dict[str, Any]]:
    """Lookup user via SECURITY DEFINER chatbot.lookup_auth_user (callable only by chatbot_auth/service)."""
    cleaned = identifier.strip()
    if not cleaned:
        return []
    async with conn.cursor() as cur:
        await cur.execute("SELECT * FROM chatbot.lookup_auth_user(%s)", (cleaned,))
        return list(await cur.fetchall())


async def get_user_by_id(conn: AsyncConnection[Any], user_id: int) -> dict[str, Any] | None:
    async with conn.cursor() as cur:
        await cur.execute(
            "SELECT user_id, name, email, role, version FROM public.users WHERE user_id = %s",
            (user_id,),
        )
        return await cur.fetchone()


async def get_user_roles(conn: AsyncConnection[Any], user_id: int, primary_role: str) -> tuple[Role, ...]:
    """Fetch all roles granted to user_id in chatbot.user_role_grant, always including primary_role."""
    async with conn.cursor() as cur:
        await cur.execute(
            "SELECT role FROM chatbot.user_role_grant WHERE user_id = %s ORDER BY role ASC",
            (user_id,),
        )
        rows = await cur.fetchall()
    roles = {Role(primary_role)}
    for row in rows:
        roles.add(Role(str(row["role"])))
    return tuple(sorted(roles, key=lambda r: r.value))


async def get_trainer_id_for_user(conn: AsyncConnection[Any], user_id: int) -> int | None:
    async with conn.cursor() as cur:
        await cur.execute(
            "SELECT trainer_id FROM public.trainer "
            "WHERE user_id = %s AND deleted_at IS NULL ORDER BY trainer_id ASC LIMIT 1",
            (user_id,),
        )
        row = await cur.fetchone()
        return int(row["trainer_id"]) if row else None


async def store_refresh_token(
    conn: AsyncConnection[Any],
    user_id: int,
    token_hash: str,
    active_role: Role,
    expires_at: datetime,
) -> None:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            INSERT INTO chatbot.refresh_token (user_id, token_hash, active_role, expires_at)
            VALUES (%s, %s, %s, %s)
            """,
            (user_id, token_hash, active_role.value, expires_at),
        )


async def consume_refresh_token(
    conn: AsyncConnection[Any],
    token_hash: str,
) -> dict[str, Any] | None:
    """Atomically fetch and revoke a valid unrevoked, unexpired refresh token."""
    async with conn.cursor() as cur:
        await cur.execute(
            """
            UPDATE chatbot.refresh_token
            SET revoked_at = NOW()
            WHERE token_hash = %s
              AND revoked_at IS NULL
              AND expires_at > NOW()
            RETURNING token_id, user_id, active_role, expires_at
            """,
            (token_hash,),
        )
        return await cur.fetchone()


async def revoke_user_refresh_tokens(conn: AsyncConnection[Any], user_id: int) -> None:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            UPDATE chatbot.refresh_token
            SET revoked_at = NOW()
            WHERE user_id = %s AND revoked_at IS NULL
            """,
            (user_id,),
        )


async def list_coach_users(conn: AsyncConnection[Any]) -> list[dict[str, Any]]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT DISTINCT u.user_id, u.name, u.email
            FROM public.users u
            LEFT JOIN chatbot.user_role_grant g ON g.user_id = u.user_id
            WHERE u.role = 'COACH' OR g.role = 'COACH'
            ORDER BY u.user_id ASC
            """
        )
        return list(await cur.fetchall())


async def list_admin_user_ids(conn: AsyncConnection[Any]) -> list[int]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT DISTINCT u.user_id
            FROM public.users u
            LEFT JOIN chatbot.user_role_grant g ON g.user_id = u.user_id
            WHERE u.role = 'ADMIN' OR g.role = 'ADMIN'
            ORDER BY u.user_id ASC
            """
        )
        rows = await cur.fetchall()
        return [int(r["user_id"]) for r in rows]


async def find_user_by_email_with_role(conn: AsyncConnection[Any], email: str) -> dict[str, Any] | None:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT u.user_id, u.name, u.email, u.role,
                   ARRAY(
                       SELECT DISTINCT r FROM (
                           SELECT u.role AS r
                           UNION ALL
                           SELECT g.role AS r FROM chatbot.user_role_grant g WHERE g.user_id = u.user_id
                       ) sub
                   ) AS roles
            FROM public.users u
            WHERE LOWER(u.email) = LOWER(%s)
            LIMIT 1
            """,
            (email.strip(),),
        )
        return await cur.fetchone()


async def list_users_paginated(
    conn: AsyncConnection[Any],
    *,
    query: str | None = None,
    role: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """List non-password user columns with optional search and role filter."""
    from psycopg import sql

    clauses: list[sql.SQL] = []
    params: list[Any] = []
    if query and query.strip():
        like = f"%{query.strip()}%"
        clauses.append(sql.SQL("(u.name ILIKE %s OR u.email ILIKE %s)"))
        params.extend([like, like])
    if role and role.strip():
        clauses.append(sql.SQL("u.role = %s"))
        params.append(role.strip().upper())

    where_sql = sql.SQL("WHERE ") + sql.SQL(" AND ").join(clauses) if clauses else sql.SQL("")
    params.extend([limit, offset])
    stmt = sql.SQL(
        """
        SELECT u.user_id, u.name, u.email, u.role, u.created_date, u.updated_date, u.updated_by, u.version,
               t.trainer_id
        FROM public.users u
        LEFT JOIN public.trainer t ON t.user_id = u.user_id AND t.deleted_at IS NULL
        {where_clause}
        ORDER BY u.user_id ASC
        LIMIT %s OFFSET %s
        """
    ).format(where_clause=where_sql)
    async with conn.cursor() as cur:
        await cur.execute(stmt, params)
        return [dict(r) for r in await cur.fetchall()]


async def count_admin_users(conn: AsyncConnection[Any]) -> int:
    async with conn.cursor() as cur:
        await cur.execute("SELECT COUNT(*)::int AS cnt FROM public.users WHERE role = 'ADMIN'")
        row = await cur.fetchone()
        return int(row["cnt"]) if row else 0


async def create_user_row(
    conn: AsyncConnection[Any],
    *,
    name: str,
    email: str,
    password_hash: str,
    role: str,
    updated_by: int | None,
) -> dict[str, Any]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            INSERT INTO public.users (name, email, password, role, updated_by)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING user_id, name, email, role, created_date, updated_date, updated_by, version
            """,
            (name.strip(), email.strip(), password_hash, role, updated_by),
        )
        row = await cur.fetchone()
        assert row is not None
        uid = int(row["user_id"])
        await cur.execute(
            """
            INSERT INTO chatbot.user_role_grant (user_id, role)
            VALUES (%s, %s)
            ON CONFLICT (user_id, role) DO NOTHING
            """,
            (uid, role),
        )
        return dict(row)


async def update_user_fields(
    conn: AsyncConnection[Any],
    user_id: int,
    *,
    name: str | None = None,
    email: str | None = None,
    role: str | None = None,
    updated_by: int,
) -> dict[str, Any] | None:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            UPDATE public.users
            SET name = COALESCE(%s, name),
                email = COALESCE(%s, email),
                role = COALESCE(%s, role),
                updated_date = NOW(),
                updated_by = %s,
                version = version + 1
            WHERE user_id = %s
            RETURNING user_id, name, email, role, created_date, updated_date, updated_by, version
            """,
            (
                name.strip() if name is not None else None,
                email.strip() if email is not None else None,
                role,
                updated_by,
                user_id,
            ),
        )
        row = await cur.fetchone()
        if row is not None and role is not None:
            await cur.execute(
                """
                INSERT INTO chatbot.user_role_grant (user_id, role)
                VALUES (%s, %s)
                ON CONFLICT (user_id, role) DO NOTHING
                """,
                (user_id, role),
            )
        return dict(row) if row else None


async def reset_user_password(
    conn: AsyncConnection[Any],
    *,
    user_id: int,
    bcrypt_hash: str,
    updated_by: int,
) -> bool:
    async with conn.cursor() as cur:
        await cur.execute(
            "SELECT chatbot.set_user_password_hash(%s, %s, %s) AS ok",
            (user_id, bcrypt_hash, updated_by),
        )
        row = await cur.fetchone()
        return bool(row and row["ok"])


async def delete_user_row(conn: AsyncConnection[Any], user_id: int) -> bool:
    async with conn.cursor() as cur:
        await cur.execute("DELETE FROM public.users WHERE user_id = %s", (user_id,))
        return cur.rowcount > 0

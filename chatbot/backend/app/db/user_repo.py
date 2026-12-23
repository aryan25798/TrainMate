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


async def get_user_by_id(
    conn: AsyncConnection[Any],
    user_id: int,
    *,
    include_deleted: bool = False,
) -> dict[str, Any] | None:
    del_clause = "" if include_deleted else "AND deleted_at IS NULL"
    async with conn.cursor() as cur:
        await cur.execute(
            f"SELECT user_id, name, email, role, active, deleted_at, invite_status, "  # noqa: S608
            f"password_reset_sent_at, password_reset_expires_at, version "
            f"FROM public.users WHERE user_id = %s {del_clause}",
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
        SELECT u.user_id, u.name, u.email, u.role, u.active, u.deleted_at,
               u.invite_status, u.password_reset_sent_at, u.password_reset_expires_at,
               u.created_date, u.updated_date, u.updated_by, u.version,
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


async def list_active_coaches_with_counts(
    conn: AsyncConnection[Any],
    *,
    query: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[dict[str, Any]]:
    from psycopg import sql

    clauses: list[sql.Composable] = [
        sql.SQL("u.deleted_at IS NULL"),
        sql.SQL("u.active = TRUE"),
        sql.SQL(
            "(u.role = 'COACH' OR EXISTS ("
            "SELECT 1 FROM chatbot.user_role_grant g WHERE g.user_id = u.user_id AND g.role = 'COACH'"
            "))"
        ),
    ]
    params: list[Any] = []
    if query and query.strip():
        like = f"%{query.strip()}%"
        clauses.append(sql.SQL("(u.name ILIKE %s OR u.email ILIKE %s)"))
        params.extend([like, like])
    params.extend([limit, offset])
    stmt = sql.SQL(
        """
        SELECT u.user_id, u.name, u.email,
               COUNT(c.cohort_id) FILTER (WHERE c.deleted_at IS NULL)::int AS cohort_count
        FROM public.users u
        LEFT JOIN public.cohort c ON c.coach_user_id = u.user_id
        WHERE {where_clause}
        GROUP BY u.user_id, u.name, u.email
        ORDER BY u.name ASC, u.user_id ASC
        LIMIT %s OFFSET %s
        """
    ).format(where_clause=sql.SQL(" AND ").join(clauses))
    async with conn.cursor() as cur:
        await cur.execute(stmt, params)
        return [dict(r) for r in await cur.fetchall()]


async def count_admin_users(conn: AsyncConnection[Any]) -> int:
    async with conn.cursor() as cur:
        await cur.execute(
            "SELECT COUNT(*)::int AS cnt FROM public.users "
            "WHERE role = 'ADMIN' AND deleted_at IS NULL AND active = TRUE"
        )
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
        await cur.execute(
            "UPDATE public.users SET deleted_at = NOW(), active = FALSE, updated_date = NOW() "
            "WHERE user_id = %s AND deleted_at IS NULL",
            (user_id,),
        )
        return cur.rowcount > 0


async def set_user_active(
    conn: AsyncConnection[Any],
    user_id: int,
    *,
    active: bool,
    updated_by: int,
) -> dict[str, Any] | None:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            UPDATE public.users
            SET active = %s,
                updated_date = NOW(),
                updated_by = %s,
                version = version + 1
            WHERE user_id = %s AND deleted_at IS NULL
            RETURNING user_id, name, email, role, active, deleted_at,
                      invite_status, password_reset_sent_at, password_reset_expires_at,
                      created_date, updated_date, updated_by, version
            """,
            (active, updated_by, user_id),
        )
        row = await cur.fetchone()
        return dict(row) if row else None


async def set_user_invite_status(conn: AsyncConnection[Any], user_id: int, status: str) -> None:
    async with conn.cursor() as cur:
        await cur.execute("UPDATE public.users SET invite_status = %s WHERE user_id = %s", (status, user_id))


async def create_password_reset_token(
    conn: AsyncConnection[Any],
    *,
    user_id: int,
    token_hash: str,
    kind: str,
    expires_at: datetime,
    created_by: int,
) -> None:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            INSERT INTO chatbot.password_reset_token (user_id, token_hash, kind, expires_at, created_by)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (user_id, token_hash, kind, expires_at, created_by),
        )
        if kind == "RESET":
            await cur.execute(
                """
                UPDATE public.users
                SET password_reset_sent_at = NOW(),
                    password_reset_expires_at = %s
                WHERE user_id = %s
                """,
                (expires_at, user_id),
            )


async def get_user_delete_preview(conn: AsyncConnection[Any], user_id: int) -> dict[str, Any] | None:
    user = await get_user_by_id(conn, user_id, include_deleted=False)
    if user is None:
        return None
    async with conn.cursor() as cur:
        await cur.execute("SELECT COUNT(*)::int AS cnt FROM chatbot.refresh_token WHERE user_id = %s", (user_id,))
        sessions_cnt = int((await cur.fetchone() or {}).get("cnt") or 0)
        await cur.execute(
            "SELECT COUNT(*)::int AS cnt FROM chatbot.password_reset_token WHERE user_id = %s", (user_id,)
        )
        resets_cnt = int((await cur.fetchone() or {}).get("cnt") or 0)
        await cur.execute("SELECT COUNT(*)::int AS cnt FROM chatbot.chat_thread WHERE user_id = %s", (user_id,))
        threads_cnt = int((await cur.fetchone() or {}).get("cnt") or 0)
        await cur.execute("SELECT COUNT(*)::int AS cnt FROM chatbot.chat_message WHERE user_id = %s", (user_id,))
        msgs_cnt = int((await cur.fetchone() or {}).get("cnt") or 0)
        await cur.execute(
            "SELECT COUNT(*)::int AS cnt FROM public.notification WHERE receiver_user_id = %s", (user_id,)
        )
        notifs_cnt = int((await cur.fetchone() or {}).get("cnt") or 0)
        await cur.execute(
            "SELECT COUNT(*)::int AS cnt FROM chatbot.simulated_email WHERE recipient_coach_user_id = %s",
            (user_id,),
        )
        emails_cnt = int((await cur.fetchone() or {}).get("cnt") or 0)
        await cur.execute(
            "SELECT trainer_id, skill_set FROM public.trainer WHERE user_id = %s AND deleted_at IS NULL",
            (user_id,),
        )
        trainer_row = await cur.fetchone()
        await cur.execute(
            """
            SELECT cohort_id, cohort_code, status
            FROM public.cohort
            WHERE coach_user_id = %s AND deleted_at IS NULL
            ORDER BY cohort_id ASC
            """,
            (user_id,),
        )
        owned_cohorts = [dict(r) for r in await cur.fetchall()]
        await cur.execute(
            "SELECT COUNT(*)::int AS cnt FROM chatbot.agent_audit_log WHERE actor_user_id = %s", (user_id,)
        )
        audit_cnt = int((await cur.fetchone() or {}).get("cnt") or 0)
        await cur.execute("SELECT COUNT(*)::int AS cnt FROM chatbot.bulk_job WHERE user_id = %s", (user_id,))
        bulk_cnt = int((await cur.fetchone() or {}).get("cnt") or 0)

    return {
        "user": dict(user),
        "remove_automatically": {
            "sessions": sessions_cnt,
            "password_reset_tokens": resets_cnt,
            "notifications": notifs_cnt,
            "synced_emails": emails_cnt,
        },
        "optional_chat_history": {"threads": threads_cnt, "messages": msgs_cnt},
        "soft_delete_trainer": dict(trainer_row) if trainer_row else None,
        "blocking_cohorts": owned_cohorts,
        "kept_history": {"audit_logs": audit_cnt, "bulk_jobs": bulk_cnt},
        "blocked": len(owned_cohorts) > 0,
    }


async def execute_safe_user_delete(
    conn: AsyncConnection[Any],
    *,
    target_user_id: int,
    actor_user_id: int,
    delete_chat_history: bool = True,
    cohort_reassignments: dict[int, int | None] | None = None,
    soft_delete_linked_trainer: bool = False,
) -> dict[str, Any]:
    """Atomic safe soft-delete of a user, cleaning personal rows and checking zero orphans before commit."""
    reassignments = cohort_reassignments or {}
    async with conn.cursor() as cur:
        # 1. Handle owned cohorts (must all be explicitly reassigned or left unassigned)
        await cur.execute(
            "SELECT cohort_id, cohort_code FROM public.cohort WHERE coach_user_id = %s AND deleted_at IS NULL",
            (target_user_id,),
        )
        owned = [dict(r) for r in await cur.fetchall()]
        for ch in owned:
            cid = int(ch["cohort_id"])
            if cid not in reassignments:
                raise ValueError(
                    f"Cohort {ch['cohort_code']} (#{cid}) is owned by this user. "
                    "Assign a new Coach or choose 'Leave unassigned' first."
                )
            new_owner = reassignments[cid]
            await cur.execute(
                "UPDATE public.cohort SET coach_user_id = %s, updated_date = NOW(), updated_by = %s, "
                "version = version + 1 WHERE cohort_id = %s",
                (new_owner, actor_user_id, cid),
            )

        # 2. Delete personal login/notification/mailbox rows
        await cur.execute("DELETE FROM chatbot.refresh_token WHERE user_id = %s", (target_user_id,))
        sessions_del = cur.rowcount
        await cur.execute("DELETE FROM chatbot.password_reset_token WHERE user_id = %s", (target_user_id,))
        resets_del = cur.rowcount
        await cur.execute("DELETE FROM public.notification WHERE receiver_user_id = %s", (target_user_id,))
        notifs_del = cur.rowcount
        await cur.execute("DELETE FROM chatbot.email_cohort_sync_log WHERE coach_user_id = %s", (target_user_id,))
        await cur.execute("DELETE FROM chatbot.simulated_email WHERE recipient_coach_user_id = %s", (target_user_id,))
        emails_del = cur.rowcount

        threads_del = 0
        msgs_del = 0
        if delete_chat_history:
            await cur.execute("DELETE FROM chatbot.chat_message WHERE user_id = %s", (target_user_id,))
            msgs_del = cur.rowcount
            await cur.execute("DELETE FROM chatbot.chat_thread WHERE user_id = %s", (target_user_id,))
            threads_del = cur.rowcount

        # 3. Soft-delete linked trainer profile ONLY when explicitly requested (Failure 16)
        trainer_soft_del = 0
        if soft_delete_linked_trainer:
            await cur.execute(
                "UPDATE public.trainer SET deleted_at = NOW(), updated_date = NOW(), updated_by = %s, "
                "version = version + 1 WHERE user_id = %s AND deleted_at IS NULL",
                (actor_user_id, target_user_id),
            )
            trainer_soft_del = cur.rowcount

        # 4. Soft-delete & deactivate user
        await cur.execute(
            "UPDATE public.users SET deleted_at = NOW(), active = FALSE, updated_date = NOW(), updated_by = %s, "
            "version = version + 1 WHERE user_id = %s AND deleted_at IS NULL",
            (actor_user_id, target_user_id),
        )
        if cur.rowcount == 0:
            raise ValueError(f"User #{target_user_id} was already deleted or not found.")

        # 5. In-transaction orphan check (rolls back entire delete if anything is inconsistent)
        await cur.execute(
            """
            SELECT COUNT(*)::int AS cnt
            FROM public.cohort c
            WHERE c.deleted_at IS NULL
              AND c.coach_user_id = %s
            """,
            (target_user_id,),
        )
        orphan_coaches = int((await cur.fetchone() or {}).get("cnt") or 0)
        if orphan_coaches > 0:
            raise RuntimeError(f"Orphan check failed: {orphan_coaches} active cohort(s) still point to deleted user.")

    return {
        "sessions_deleted": sessions_del,
        "reset_tokens_deleted": resets_del,
        "notifications_deleted": notifs_del,
        "emails_deleted": emails_del,
        "threads_deleted": threads_del,
        "messages_deleted": msgs_del,
        "trainers_soft_deleted": trainer_soft_del,
        "cohorts_reassigned": len(owned),
    }

"""Authentication endpoints: login, refresh, logout, switch-role, and profile."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from app.api.dependencies import get_current_caller, get_db_manager, verify_csrf_double_submit
from app.api.errors import ApiError
from app.auth.jwt_service import create_access_token, generate_csrf_token, generate_refresh_token, hash_token
from app.auth.models import CallerContext, Role, normalize_role
from app.auth.passwords import verify_password
from app.auth.rate_limiter import RateLimiter
from app.config import Settings, get_settings
from app.db import user_repo
from app.db.pool import DatabaseManager
from app.db.transactions import rls_transaction
from app.guardrail.policy import get_permissions_for_role
from app.observability.metrics import AUTH_DENIALS_TOTAL

router = APIRouter(tags=["auth"])


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    identifier: str = Field(min_length=1, max_length=150)
    password: str = Field(min_length=1, max_length=255)


class SwitchRoleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Role


class UserProfileResponse(BaseModel):
    user_id: int
    email: str
    name: str
    role: Role
    available_roles: list[Role]
    coach_id: int | None
    trainer_id: int | None
    permissions: list[str] = Field(default_factory=list)


class AuthSessionResponse(BaseModel):
    access_token: str
    token_type: str = "Bearer"  # noqa: S105
    expires_in: int
    csrf_token: str
    user: UserProfileResponse


def _get_login_limiter(request: Request, settings: Settings) -> RateLimiter:
    limiter: RateLimiter | None = getattr(request.app.state, "login_limiter", None)
    if limiter is None:
        limiter = RateLimiter(
            max_attempts=settings.rate_limit_login_per_minute,
            window_seconds=60,
            lockout_seconds=settings.rate_limit_lockout_seconds,
        )
        request.app.state.login_limiter = limiter
    return limiter


def _set_auth_cookies(response: Response, refresh_raw: str, csrf_token: str, settings: Settings) -> None:
    response.set_cookie(
        key="tm_refresh",
        value=refresh_raw,
        httponly=True,
        secure=settings.csrf_cookie_secure,
        samesite="lax",
        path="/api",
        max_age=settings.refresh_token_ttl_seconds,
    )
    response.set_cookie(
        key="tm_csrf",
        value=csrf_token,
        httponly=False,
        secure=settings.csrf_cookie_secure,
        samesite="lax",
        path="/",
        max_age=settings.refresh_token_ttl_seconds,
    )


def _clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(key="tm_refresh", path="/api")
    response.delete_cookie(key="tm_csrf", path="/")


@router.post("/login", response_model=AuthSessionResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: DatabaseManager = Depends(get_db_manager),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> AuthSessionResponse:
    assert db.app_pool is not None
    limiter = _get_login_limiter(request, settings)
    client_ip = request.client.host if request.client else "unknown"
    ident_key = f"acct:{payload.identifier.strip().lower()}"
    ip_key = f"ip:{client_ip}"

    ip_ok, ip_wait = await limiter.check_allowed(ip_key)
    acct_ok, acct_wait = await limiter.check_allowed(ident_key)
    if not ip_ok or not acct_ok:
        retry_after = max(ip_wait, acct_wait)
        raise ApiError(
            429,
            "rate_limited",
            f"Too many login attempts. Retry in {retry_after} seconds.",
            details={"retry_after_seconds": retry_after},
        )

    from typing import Any

    matched_user: dict[str, Any] | None = None
    available_roles: tuple[Role, ...] = ()
    trainer_id: int | None = None

    async with rls_transaction(db.app_pool, None, set_chatbot_role=settings.db_set_chatbot_role, access="auth") as conn:
        candidates = await user_repo.find_users_by_identifier(conn, payload.identifier)
        for cand in candidates:
            if verify_password(payload.password, str(cand.get("password") or "")):
                matched_user = cand
                break

        if matched_user is None:
            AUTH_DENIALS_TOTAL.labels(layer="login_bad_credentials").inc()
            raise ApiError(401, "invalid_credentials", "Invalid login ID or password")

        user_id = int(matched_user["user_id"])
        primary_role = normalize_role(str(matched_user["role"]))
        available_roles = await user_repo.get_user_roles(conn, user_id, primary_role.value)
        if primary_role == Role.TRAINER:
            trainer_id = await user_repo.get_trainer_id_for_user(conn, user_id)

        caller = CallerContext(
            user_id=user_id,
            email=str(matched_user["email"]),
            name=str(matched_user["name"]),
            role=primary_role,
            available_roles=available_roles,
            coach_id=user_id if primary_role == Role.COACH else None,
            trainer_id=trainer_id,
        )

        refresh_raw, refresh_digest = generate_refresh_token()
        expires_at = datetime.now(UTC) + timedelta(seconds=settings.refresh_token_ttl_seconds)
        await user_repo.store_refresh_token(conn, user_id, refresh_digest, primary_role, expires_at)

    await limiter.reset(ident_key)
    access_token, expires_in = create_access_token(caller, settings)
    csrf_token = generate_csrf_token()
    _set_auth_cookies(response, refresh_raw, csrf_token, settings)

    return AuthSessionResponse(
        access_token=access_token,
        expires_in=expires_in,
        csrf_token=csrf_token,
        user=UserProfileResponse(
            user_id=caller.user_id,
            email=caller.email,
            name=caller.name,
            role=caller.role,
            available_roles=list(caller.available_roles),
            coach_id=caller.coach_id,
            trainer_id=caller.trainer_id,
            permissions=get_permissions_for_role(caller.role),
        ),
    )


@router.post("/refresh", response_model=AuthSessionResponse, dependencies=[Depends(verify_csrf_double_submit)])
async def refresh_session(
    request: Request,
    response: Response,
    db: DatabaseManager = Depends(get_db_manager),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> AuthSessionResponse:
    assert db.app_pool is not None
    raw_refresh = request.cookies.get("tm_refresh")
    if not raw_refresh:
        raise ApiError(401, "unauthorized", "Missing refresh session")

    token_digest = hash_token(raw_refresh)
    async with rls_transaction(db.app_pool, None, set_chatbot_role=settings.db_set_chatbot_role, access="auth") as conn:
        consumed = await user_repo.consume_refresh_token(conn, token_digest)
        if consumed is None:
            raise ApiError(401, "unauthorized", "Invalid or expired refresh session")

        user_id = int(consumed["user_id"])
        active_role = normalize_role(str(consumed["active_role"]))
        user_row = await user_repo.get_user_by_id(conn, user_id)
        if user_row is None or not user_row.get("active", True) or user_row.get("deleted_at") is not None:
            raise ApiError(401, "unauthorized", "User account is deactivated or no longer exists")

        available_roles = await user_repo.get_user_roles(conn, user_id, str(user_row["role"]))
        if active_role not in available_roles:
            active_role = normalize_role(str(user_row["role"]))

        trainer_id = await user_repo.get_trainer_id_for_user(conn, user_id) if active_role == Role.TRAINER else None
        caller = CallerContext(
            user_id=user_id,
            email=str(user_row["email"]),
            name=str(user_row["name"]),
            role=active_role,
            available_roles=available_roles,
            coach_id=user_id if active_role == Role.COACH else None,
            trainer_id=trainer_id,
        )

        new_raw, new_digest = generate_refresh_token()
        expires_at = datetime.now(UTC) + timedelta(seconds=settings.refresh_token_ttl_seconds)
        await user_repo.store_refresh_token(conn, user_id, new_digest, active_role, expires_at)

    access_token, expires_in = create_access_token(caller, settings)
    csrf_token = generate_csrf_token()
    _set_auth_cookies(response, new_raw, csrf_token, settings)

    return AuthSessionResponse(
        access_token=access_token,
        expires_in=expires_in,
        csrf_token=csrf_token,
        user=UserProfileResponse(
            user_id=caller.user_id,
            email=caller.email,
            name=caller.name,
            role=caller.role,
            available_roles=list(caller.available_roles),
            coach_id=caller.coach_id,
            trainer_id=caller.trainer_id,
            permissions=get_permissions_for_role(caller.role),
        ),
    )


@router.post("/logout", dependencies=[Depends(verify_csrf_double_submit)])
async def logout(
    response: Response,
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
    db: DatabaseManager = Depends(get_db_manager),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> dict[str, bool]:
    assert db.app_pool is not None
    async with rls_transaction(
        db.app_pool, caller, set_chatbot_role=settings.db_set_chatbot_role, access="auth"
    ) as conn:
        await user_repo.revoke_user_refresh_tokens(conn, caller.user_id)
    _clear_auth_cookies(response)
    return {"logged_out": True}


@router.post("/switch-role", response_model=AuthSessionResponse)
async def switch_role(
    payload: SwitchRoleRequest,
    response: Response,
    caller: CallerContext = Depends(get_current_caller),  # noqa: B008
    db: DatabaseManager = Depends(get_db_manager),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> AuthSessionResponse:
    """Switch active role strictly within server-granted roles (never client-supplied)."""
    assert db.app_pool is not None
    async with rls_transaction(
        db.app_pool, caller, set_chatbot_role=settings.db_set_chatbot_role, access="auth"
    ) as conn:
        user_row = await user_repo.get_user_by_id(conn, caller.user_id)
        if user_row is None:
            raise ApiError(401, "unauthorized", "User account no longer exists")
        granted = await user_repo.get_user_roles(conn, caller.user_id, str(user_row["role"]))
        if payload.role not in granted:
            AUTH_DENIALS_TOTAL.labels(layer="switch_role").inc()
            raise ApiError(403, "forbidden", f"Role {payload.role.value} is not granted to this account")

        trainer_id = (
            await user_repo.get_trainer_id_for_user(conn, caller.user_id) if payload.role == Role.TRAINER else None
        )
        new_caller = CallerContext(
            user_id=caller.user_id,
            email=caller.email,
            name=caller.name,
            role=payload.role,
            available_roles=granted,
            coach_id=caller.user_id if payload.role == Role.COACH else None,
            trainer_id=trainer_id,
        )
        refresh_raw, refresh_digest = generate_refresh_token()
        expires_at = datetime.now(UTC) + timedelta(seconds=settings.refresh_token_ttl_seconds)
        await user_repo.store_refresh_token(conn, caller.user_id, refresh_digest, payload.role, expires_at)

    access_token, expires_in = create_access_token(new_caller, settings)
    csrf_token = generate_csrf_token()
    _set_auth_cookies(response, refresh_raw, csrf_token, settings)

    return AuthSessionResponse(
        access_token=access_token,
        expires_in=expires_in,
        csrf_token=csrf_token,
        user=UserProfileResponse(
            user_id=new_caller.user_id,
            email=new_caller.email,
            name=new_caller.name,
            role=new_caller.role,
            available_roles=list(new_caller.available_roles),
            coach_id=new_caller.coach_id,
            trainer_id=new_caller.trainer_id,
            permissions=get_permissions_for_role(new_caller.role),
        ),
    )


@router.get("/me", response_model=UserProfileResponse)
async def current_profile(caller: CallerContext = Depends(get_current_caller)) -> UserProfileResponse:  # noqa: B008
    return UserProfileResponse(
        user_id=caller.user_id,
        email=caller.email,
        name=caller.name,
        role=caller.role,
        available_roles=list(caller.available_roles),
        coach_id=caller.coach_id,
        trainer_id=caller.trainer_id,
        permissions=get_permissions_for_role(caller.role),
    )

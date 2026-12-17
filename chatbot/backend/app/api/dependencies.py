"""FastAPI security dependencies (verified JWT caller, CSRF check, role guards)."""

from __future__ import annotations

from fastapi import Depends, Header, Request

from app.api.errors import ApiError
from app.auth.jwt_service import TokenVerificationError, decode_access_token
from app.auth.models import CallerContext, Role
from app.config import Settings, get_settings
from app.db.pool import DatabaseManager
from app.observability.logging import ctx_role, ctx_user_id
from app.observability.metrics import AUTH_DENIALS_TOTAL


def get_db_manager(request: Request) -> DatabaseManager:
    manager: DatabaseManager | None = getattr(request.app.state, "db", None)
    if manager is None:
        raise ApiError(503, "db_unavailable", "Database manager is not initialized")
    return manager


def get_current_caller(
    request: Request,
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> CallerContext:
    """Authenticate caller exclusively from a verified Bearer JWT."""
    if not authorization or not authorization.startswith("Bearer "):
        AUTH_DENIALS_TOTAL.labels(layer="api_auth").inc()
        raise ApiError(401, "unauthorized", "Authentication required")

    token = authorization[len("Bearer ") :].strip()
    if not token:
        AUTH_DENIALS_TOTAL.labels(layer="api_auth").inc()
        raise ApiError(401, "unauthorized", "Authentication required")

    try:
        caller = decode_access_token(token, settings)
    except TokenVerificationError as exc:
        AUTH_DENIALS_TOTAL.labels(layer="api_auth").inc()
        raise ApiError(401, "unauthorized", str(exc)) from exc

    request.state.caller = caller
    ctx_user_id.set(caller.user_id)
    ctx_role.set(caller.role.value)
    return caller


def require_roles(*allowed_roles: Role):  # type: ignore[no-untyped-def]
    """Dependency enforcing exact role membership at the API layer."""
    allowed = frozenset(allowed_roles)

    def _check(caller: CallerContext = Depends(get_current_caller)) -> CallerContext:  # noqa: B008
        if caller.role not in allowed:
            AUTH_DENIALS_TOTAL.labels(layer="api_rbac").inc()
            raise ApiError(
                403,
                "forbidden",
                f"Role {caller.role.value} is not permitted to access this resource",
            )
        return caller

    return _check


def verify_csrf_double_submit(
    request: Request,
    x_csrf_token: str | None = Header(default=None),
) -> None:
    """Validate CSRF double-submit token for cookie-authenticated endpoints."""
    csrf_cookie = request.cookies.get("tm_csrf")
    if not csrf_cookie or not x_csrf_token or csrf_cookie != x_csrf_token:
        AUTH_DENIALS_TOTAL.labels(layer="api_csrf").inc()
        raise ApiError(403, "csrf_failed", "CSRF validation failed")

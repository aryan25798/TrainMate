"""HTTP security middleware: Request ID, Security Headers, Body Limit, Identity Spoof Guard."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import Awaitable, Callable

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp

from app.observability.logging import ctx_request_id, ctx_role, ctx_thread_id, ctx_user_id, get_logger
from app.observability.metrics import AUTH_DENIALS_TOTAL, HTTP_REQUEST_LATENCY, HTTP_REQUESTS_TOTAL

logger = get_logger(__name__)

_FORBIDDEN_IDENTITY_HEADERS = frozenset({"x-user-id", "x-role", "x-trainer-id", "x-coach-id"})
_FORBIDDEN_IDENTITY_QUERY = frozenset({"user_id", "role", "email", "trainer_id", "coach_id"})
_FORBIDDEN_IDENTITY_BODY_PROTECTED = frozenset({"user_id", "role", "trainer_id", "coach_id"})


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Attach request_id, log request lifecycle, and record HTTP metrics."""

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        req_id = request.headers.get("X-Request-Id") or str(uuid.uuid4())
        request.state.request_id = req_id
        ctx_request_id.set(req_id)
        ctx_thread_id.set(None)
        ctx_user_id.set(None)
        ctx_role.set(None)

        start = time.perf_counter()
        response = await call_next(request)
        elapsed = time.perf_counter() - start
        route_path = request.url.path
        HTTP_REQUESTS_TOTAL.labels(
            method=request.method,
            route=route_path,
            status=str(response.status_code),
        ).inc()
        HTTP_REQUEST_LATENCY.labels(method=request.method, route=route_path).observe(elapsed)
        response.headers["X-Request-Id"] = req_id
        return response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Apply strict security headers to every HTTP response."""

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'self'"
        )
        if request.url.scheme == "https":
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response


class BodyLimitAndSpoofGuardMiddleware(BaseHTTPMiddleware):
    """Enforce request body size cap and reject client-supplied identity fields (Section 6.1)."""

    def __init__(self, app: ASGIApp, max_body_bytes: int) -> None:
        super().__init__(app)
        self._max_body_bytes = max_body_bytes

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        req_id = getattr(request.state, "request_id", "unknown")

        # 1. Reject spoofed identity headers anywhere
        for hdr in request.headers:
            if hdr.lower() in _FORBIDDEN_IDENTITY_HEADERS:
                AUTH_DENIALS_TOTAL.labels(layer="spoof_header").inc()
                return JSONResponse(
                    status_code=400,
                    content={
                        "code": "identity_spoof_rejected",
                        "message": f"Client-supplied identity header '{hdr}' is forbidden",
                        "request_id": req_id,
                    },
                )

        # 2. Reject identity query params on protected routes
        path = request.url.path
        is_auth_route = path.startswith("/api/auth/") or path.startswith("/api/v1/auth/")
        is_admin_email = path.endswith("/admin/emails")
        if not is_auth_route:
            for qk in request.query_params:
                if qk.lower() in _FORBIDDEN_IDENTITY_QUERY:
                    AUTH_DENIALS_TOTAL.labels(layer="spoof_query").inc()
                    return JSONResponse(
                        status_code=400,
                        content={
                            "code": "identity_spoof_rejected",
                            "message": f"Client-supplied identity query parameter '{qk}' is forbidden",
                            "request_id": req_id,
                        },
                    )

        # 3. Enforce max body size & inspect JSON body on non-auth routes
        content_len = request.headers.get("content-length")
        if content_len and content_len.isdigit() and int(content_len) > self._max_body_bytes:
            return JSONResponse(
                status_code=413,
                content={
                    "code": "payload_too_large",
                    "message": "Request body exceeds maximum allowed size",
                    "request_id": req_id,
                },
            )

        if request.method in {"POST", "PUT", "PATCH"}:
            body_bytes = await request.body()
            if len(body_bytes) > self._max_body_bytes:
                return JSONResponse(
                    status_code=413,
                    content={
                        "code": "payload_too_large",
                        "message": "Request body exceeds maximum allowed size",
                        "request_id": req_id,
                    },
                )
            content_type = request.headers.get("content-type", "")
            if body_bytes and "application/json" in content_type.lower() and not is_auth_route:
                try:
                    parsed = json.loads(body_bytes.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    parsed = None
                if isinstance(parsed, dict):
                    forbidden_keys = set(_FORBIDDEN_IDENTITY_BODY_PROTECTED)
                    if not is_admin_email:
                        forbidden_keys.add("email")
                    bad = [k for k in parsed if k.lower() in forbidden_keys]
                    if bad:
                        AUTH_DENIALS_TOTAL.labels(layer="spoof_body").inc()
                        return JSONResponse(
                            status_code=400,
                            content={
                                "code": "identity_spoof_rejected",
                                "message": f"Client-supplied identity field(s) {bad} are forbidden",
                                "request_id": req_id,
                            },
                        )

        return await call_next(request)

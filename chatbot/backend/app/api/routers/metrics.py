"""Internal Prometheus metrics endpoint."""

from __future__ import annotations

import hmac

from fastapi import APIRouter, Depends, Header, Response

from app.api.errors import ApiError
from app.config import Settings, get_settings
from app.observability.metrics import render_metrics

router = APIRouter(tags=["observability"])


@router.get("/metrics")
async def metrics_endpoint(
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> Response:
    if settings.metrics_auth_token:
        expected = f"Bearer {settings.metrics_auth_token}"
        if not authorization or not hmac.compare_digest(authorization, expected):
            raise ApiError(401, "unauthorized", "Metrics authentication required")
    body, content_type = render_metrics()
    return Response(content=body, media_type=content_type)

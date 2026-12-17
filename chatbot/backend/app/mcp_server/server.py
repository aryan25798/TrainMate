"""Official Python MCP SDK server exposing TrainMate typed tools."""

from __future__ import annotations

import json
from typing import Any

from mcp.server.fastmcp import Context, FastMCP

from app.auth.jwt_service import decode_access_token
from app.auth.models import CallerContext
from app.config import Settings, get_settings
from app.db.pool import DatabaseManager
from app.mcp_server.executor import ToolExecutor
from app.mcp_server.registry import TOOL_REGISTRY


def create_mcp_server(settings: Settings | None = None) -> FastMCP:
    """Create the FastMCP server registering all 23 TrainMate tools."""
    cfg = settings or get_settings()
    mcp = FastMCP(
        name="trainmate-operations-mcp",
        host=cfg.mcp_host,
        port=cfg.mcp_port,
    )
    db = DatabaseManager(cfg)
    executor = ToolExecutor(db, cfg)

    async def _ensure_pool() -> None:
        if db.app_pool is None:
            await db.open()

    def _extract_caller(ctx: Context[Any, Any, Any]) -> CallerContext:
        req_ctx = ctx.request_context
        meta = getattr(req_ctx, "meta", None)
        token: str | None = None
        if isinstance(meta, dict):
            token = meta.get("auth_token")
        elif meta is not None:
            token = getattr(meta, "auth_token", None)
        if not token:
            request = getattr(req_ctx, "request", None)
            if request is not None and hasattr(request, "headers"):
                auth_hdr = request.headers.get("authorization", "")
                if auth_hdr.startswith("Bearer "):
                    token = auth_hdr[7:].strip()
        if not token:
            raise PermissionError("Verified Bearer JWT required in MCP metadata or Authorization header")
        return decode_access_token(token, cfg)

    for tool_name, spec in TOOL_REGISTRY.items():
        # Bind loop variables cleanly
        def _make_tool(name: str = tool_name, desc: str = spec.description) -> Any:
            async def _mcp_tool(arguments: dict[str, Any], ctx: Context[Any, Any, Any]) -> str:
                await _ensure_pool()
                caller = _extract_caller(ctx)
                result = await executor.execute(
                    caller=caller,
                    tool_name=name,
                    raw_args=arguments,
                )
                return json.dumps(result.model_dump(mode="json"))

            _mcp_tool.__name__ = name
            _mcp_tool.__doc__ = desc
            return _mcp_tool

        mcp.tool(name=tool_name, description=spec.description)(_make_tool())

    return mcp

"""MCP client adapter used by LangGraph agents (remote HTTP MCP or local MCP executor)."""

from __future__ import annotations

import json
from typing import Any

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from app.auth.jwt_service import create_access_token
from app.auth.models import CallerContext
from app.config import Settings
from app.mcp_server.executor import ToolExecutor
from app.mcp_server.schemas import ToolErrorCode, ToolErrorModel, ToolExecutionResult


class MCPToolClient:
    """Calls the MCP server over Streamable HTTP when MCP_SERVER_URL is set, else local ToolExecutor."""

    def __init__(self, executor: ToolExecutor, settings: Settings) -> None:
        self._executor = executor
        self._settings = settings

    async def call_tool(
        self,
        *,
        caller: CallerContext,
        tool_name: str,
        arguments: dict[str, Any],
        thread_id: str | None = None,
        idempotency_key: str | None = None,
        request_id: str | None = None,
        hitl_approved: bool = False,
    ) -> ToolExecutionResult:
        # HITL approvals and remote-unconfigured mode use direct transactional executor
        if not self._settings.mcp_server_url or hitl_approved:
            return await self._executor.execute(
                caller=caller,
                tool_name=tool_name,
                raw_args=arguments,
                thread_id=thread_id,
                idempotency_key=idempotency_key,
                request_id=request_id,
                hitl_approved=hitl_approved,
            )

        token, _ = create_access_token(caller, self._settings)
        try:
            async with (
                streamablehttp_client(
                    self._settings.mcp_server_url,
                    headers={"Authorization": f"Bearer {token}"},
                ) as (read_stream, write_stream, _),
                ClientSession(read_stream, write_stream) as session,
            ):
                await session.initialize()
                mcp_res = await session.call_tool(tool_name, {"arguments": arguments})
                if not mcp_res.content:
                    return ToolExecutionResult(
                        ok=False,
                        tool_name=tool_name,
                        error=ToolErrorModel(code=ToolErrorCode.TRANSIENT, message="Empty MCP response"),
                    )
                first_block = mcp_res.content[0]
                raw_text = getattr(first_block, "text", "{}")
                parsed = json.loads(raw_text)
                return ToolExecutionResult.model_validate(parsed)
        except Exception as exc:
            return ToolExecutionResult(
                ok=False,
                tool_name=tool_name,
                error=ToolErrorModel(
                    code=ToolErrorCode.TRANSIENT,
                    message=f"MCP transport error: {type(exc).__name__}",
                ),
            )

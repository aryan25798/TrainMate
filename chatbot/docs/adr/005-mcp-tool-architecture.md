# ADR-005: Official MCP SDK Tool Server and Direct/HTTP Client Adapter

- **Status**: Accepted
- **Date**: 2026-12-17

## Context
Section 3.1 and Section 9.3 specify an MCP server built with the official Python `mcp` SDK exposing typed tools, deployed as a separate container in Compose/production, with LangGraph agents acting as an MCP client.

## Decision
1. Implement all 23 typed tools in `backend/app/mcp_server/` using the official `mcp` Python SDK (`FastMCP` / `Server`) with Pydantic v2 input/output validation and a server-injected `CallerContext` (never accepted from LLM arguments).
2. Run the MCP server as a standalone service (`python -m app.mcp_server`) supporting `stdio` and Streamable HTTP (`--transport streamable-http`) for containerized separation.
3. Provide a typed `MCPClient` adapter in `backend/app/mcp_server/client.py` that connects over Streamable HTTP when `MCP_SERVER_URL` is configured (Compose/prod) or invokes the MCP server tools in-process via MCP protocol/session in single-process test runs while keeping the exact same schema, guardrail, and RLS enforcement.

## Consequences
- True process separation in Docker Compose and production while keeping unit/integration/Playwright tests fast and deterministic.

"""Standalone entrypoint for running the TrainMate MCP server container."""

from __future__ import annotations

import argparse

from app.config import get_settings
from app.mcp_server.server import create_mcp_server
from app.observability.logging import configure_logging


def main() -> None:
    parser = argparse.ArgumentParser(description="TrainMate Operations MCP Server")
    parser.add_argument(
        "--transport",
        choices=["stdio", "streamable-http"],
        default="streamable-http",
    )
    args = parser.parse_args()
    settings = get_settings()
    configure_logging(settings.log_level)
    server = create_mcp_server(settings)
    server.run(transport=args.transport)


if __name__ == "__main__":
    main()

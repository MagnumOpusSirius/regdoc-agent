"""The same tools, served over MCP (Model Context Protocol).

agent.py runs the loop itself. This file shows the other setup: you ship only
the tool layer as an MCP server, and an MCP client runs the loop. The client
can be Claude Desktop, Claude Code, or your own agent. The host app shows the
user each tool call and asks for approval, guided by the annotations below.

Run it:     python -m regdoc.mcp_server --user maya
Claude Code: claude mcp add regdoc -- /path/to/.venv/bin/python -m regdoc.mcp_server --user maya

Identity: over stdio the server runs as one fixed user. A real multi-user
deployment uses the HTTP transport with OAuth, and maps each token to a user.
"""

from __future__ import annotations

import argparse
import asyncio
import json

import mcp.types as types
from mcp.server import Server
from mcp.server.stdio import stdio_server

from .platform import USERS, Platform, PlatformError, User
from .tools import TOOLS_BY_NAME, tools_for, validate_args


def build_server(platform: Platform, user: User) -> Server:
    async def list_tools(ctx, params) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[
            types.Tool(
                name=t.name,
                description=t.description,
                input_schema=t.input_schema,
                # Hints for the host app: reads can run freely, writes should be confirmed.
                annotations=types.ToolAnnotations(read_only_hint=not t.is_write,
                                                  destructive_hint=t.is_write),
            )
            for t in tools_for(user)  # same least-privilege filter as the agent
        ])

    async def call_tool(ctx, params: types.CallToolRequestParams) -> types.CallToolResult:
        def fail(message: str) -> types.CallToolResult:
            return types.CallToolResult(content=[types.TextContent(type="text", text=message)],
                                        is_error=True)

        tool = TOOLS_BY_NAME.get(params.name)
        if tool is None or tool not in tools_for(user):
            return fail(f"Tool '{params.name}' is not available to the {user.role} role.")
        args = params.arguments or {}
        problems = validate_args(tool, args)
        if problems:
            return fail("Invalid arguments: " + "; ".join(problems))
        try:
            output = tool.handler(platform, user, args)
        except PlatformError as exc:
            return fail(f"{type(exc).__name__}: {exc}")
        return types.CallToolResult(content=[types.TextContent(type="text", text=json.dumps(output))])

    return Server("regdoc", version="0.1.0", on_list_tools=list_tools, on_call_tool=call_tool)


async def _main(user_id: str) -> None:
    server = build_server(Platform(), USERS[user_id])
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="RegDoc MCP server (stdio)")
    parser.add_argument("--user", choices=sorted(USERS), default="vera")
    asyncio.run(_main(parser.parse_args().user))

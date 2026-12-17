"""WvH WhatsApp: the connection to Claude.

Only the transport lives here; every rule is in tools.py. Logs carry tool names and
error types, never message text.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from typing import Any

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import TextContent, Tool, ToolAnnotations

from . import tools
from .config import DEFAULT_INSTALL, ConfigError, install_name, load_config

logging.basicConfig(
    level=os.environ.get("WVH_WHATSAPP_LOG_LEVEL", "WARNING").upper(),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("wvh_whatsapp_mcp")

_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="wvh-whatsapp-io")


def _tool(spec: dict[str, Any]) -> Tool:
    opens = spec["name"] == "open_reply"
    return Tool(
        name=spec["name"],
        description=spec["description"],
        inputSchema={"type": "object", "properties": spec["properties"], "required": spec.get("required", [])},
        annotations=ToolAnnotations(readOnlyHint=not opens, destructiveHint=False, openWorldHint=False),
    )


def build_server() -> Server:
    try:
        name, owner = install_name(), load_config().owner_name
    except ConfigError as exc:
        log.error("Settings problem: %s", exc)
        name, owner = DEFAULT_INSTALL, "the owner"
    server = Server(name, instructions=tools.instructions(owner))

    @server.list_tools()
    async def _list_tools() -> list[Tool]:
        return [_tool(spec) for spec in tools.tool_specs()]

    @server.call_tool()
    async def _call_tool(tool: str, arguments: dict[str, Any] | None) -> list[TextContent]:
        loop = asyncio.get_running_loop()
        try:
            result = await loop.run_in_executor(_executor, partial(tools.call, tool, arguments or {}))
        except (ConfigError, tools.WhatsAppError) as exc:
            result = {"error": str(exc)}
        except Exception as exc:  # noqa: BLE001
            log.error("Unhandled %s in %s", type(exc).__name__, tool)  # the type only: the text could quote a message
            result = {"error": f"Internal error in {tool}. Check the connector's log."}
        return [TextContent(type="text", text=json.dumps(result, ensure_ascii=False, indent=2))]

    return server


def main() -> None:
    async def _run() -> None:
        server = build_server()
        async with stdio_server() as (read, write):
            await server.run(read, write, server.create_initialization_options())

    asyncio.run(_run())


if __name__ == "__main__":
    main()

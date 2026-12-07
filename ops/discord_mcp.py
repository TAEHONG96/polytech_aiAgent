"""MCP client. Each operation opens a fresh stdio session across the local relay."""
import asyncio
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from ops.config import ROOT
from ops.discord_reports import RUN_ID

TOOLS = {"run_smoke_test", "run_regression_test", "get_test_result"}


class Unavailable(ValueError):
    """The MCP transport or tool could not complete the request."""


class Playwright:
    def __init__(self, socket_path: Path):
        self.parameters = StdioServerParameters(
            command=sys.executable, args=["-m", "ops.mcp_bridge", "connect", str(socket_path)],
            cwd=ROOT, env={},
        )

    async def request(self, name: str | None = None, arguments: dict | None = None):
        if name is not None and name not in TOOLS:
            raise ValueError("Unregistered test operation.")
        try:
            async with asyncio.timeout(15), stdio_client(self.parameters, errlog=sys.stderr) as (reader, writer):
                async with ClientSession(reader, writer) as session:
                    await session.initialize()
                    if name is None:
                        return {tool.name for tool in (await session.list_tools()).tools}
                    response = await session.call_tool(name, arguments)
                    if response.isError or not isinstance(response.structuredContent, dict):
                        raise Unavailable("MCP rejected the request. Check the run ID or try again when idle.")
                    return response.structuredContent
        except Exception:
            raise Unavailable("MCP request failed. Verify the execution ID, availability and concurrent runs.") from None

    async def result(self, run_id: str) -> dict:
        if not RUN_ID.fullmatch(run_id):
            raise ValueError("Invalid execution ID.")
        return await self.request("get_test_result", {"run_id": run_id})

    async def start(self, kind: str, environment: str) -> dict:
        tool = {"smoke": "run_smoke_test", "regression": "run_regression_test"}[kind]
        return await self.request(tool, {"environment": environment})

    async def wait(self, run_id: str, *, interval: int = 8) -> dict:
        async with asyncio.timeout(2250):
            while True:
                try:
                    row = await self.result(run_id)
                except Unavailable:
                    await asyncio.sleep(interval)
                    continue
                if row["status"] != "running":
                    return row
                await asyncio.sleep(interval)

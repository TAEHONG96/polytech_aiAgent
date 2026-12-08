"""Local stdio MCP entry point for the three registered QA operations."""
import asyncio
from threading import Thread

from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, ToolAnnotations

from ops.test_runner import RUN_ID, get_result, start

server = Server("DCO Playwright")
RESULT = {
    "type": "object",
    "required": ["run_id", "test_type", "environment", "status", "total", "passed", "failed",
                 "skipped", "duration_seconds", "failed_tests", "report_path"],
    "properties": {
        "run_id": {"type": "string", "pattern": "^" + RUN_ID.pattern + "$"},
        "test_type": {"type": "string", "enum": ["smoke", "regression"]},
        "environment": {"type": "string", "enum": ["qa", "production"]},
        "status": {"enum": ["running", "passed", "failed", "timed_out", "busy", "error", "interrupted"]},
        **{key: {"type": "integer", "minimum": 0} for key in ("total", "passed", "failed", "skipped", "flaky")},
        "started_at": {"type": "string", "format": "date-time"},
        "ended_at": {"type": ["string", "null"], "format": "date-time"},
        "duration_seconds": {"type": ["number", "null"]},
        "failed_tests": {"type": "array", "items": {
            "type": "object", "required": ["name", "error"],
            "properties": {"name": {"type": "string"}, "error": {"type": "string"}},
        }},
        "error": {"type": "string"},
        "artifacts": {"type": "array", "items": {"type": "string"}},
        "report_path": {"type": "string"},
        "recheck": {"type": "boolean"},
        "recheck_of": {"type": ["string", "null"]},
        "notification": {"type": "string"},
        "discord_notification": {"type": "string"},
        "qa_fault": {"type": ["string", "null"], "pattern": "^[0-9a-f]{32}$"},
    },
}


def schema(properties: dict, required: tuple = ()) -> dict:
    return {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False}


@server.list_tools()
async def list_tools() -> list[Tool]:
    return [
        Tool(name="run_smoke_test",
             description="Start Playwright smoke and return its run ID. QA uses an isolated Fake stack (600s). "
                         "Configured production uses a synthetic training account for login and reads (150s).",
             inputSchema=schema({"environment": {"type": "string", "enum": ["qa", "production"], "default": "qa"}}),
             outputSchema=RESULT),
        Tool(name="run_regression_test",
             description="Start the Fake Playwright regression in disposable QA (2100s). "
                         "Returns a run ID. A shared lock rejects concurrent runs.",
             inputSchema=schema({"environment": {"type": "string", "enum": ["qa"], "default": "qa"}}),
             outputSchema=RESULT),
        Tool(name="get_test_result",
             description="Get progress or final results for a run ID. Artifact paths are relative to private state.",
             inputSchema=schema({"run_id": {"type": "string", "pattern": "^" + RUN_ID.pattern + "$"}}, ("run_id",)),
             outputSchema=RESULT, annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False)),
    ]


@server.call_tool()
async def call_tool(name: str, arguments: dict) -> dict:
    if name == "get_test_result":
        return get_result(arguments["run_id"])
    test_type = {"run_smoke_test": "smoke", "run_regression_test": "regression"}.get(name)
    if test_type is None:
        raise ValueError("Unknown test tool.")
    result, process = start(test_type, arguments.get("environment", "qa"))
    Thread(target=process.wait, daemon=True).start()
    return result


async def main() -> None:
    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())


if __name__ == "__main__":
    asyncio.run(main())

"""Private Factory queue tools over stdio. Launch with the trusted operator environment."""

import asyncio
import os
import re
import sys
from pathlib import Path
from typing import Any, Literal

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

sys.path.insert(0, str(Path(__file__).resolve().parent))
import agent

STATES = {"queued", "running", "blocked", "failed", "timeout", "interrupted", "succeeded"}
READ = ToolAnnotations(readOnlyHint=True)


class Factory(FastMCP):
    async def list_tools(self):
        tools = await super().list_tools()
        for tool in tools:
            tool.inputSchema["additionalProperties"] = False
        return tools

    async def call_tool(self, name, arguments):
        # FastMCP ignores unknown fields by default. All inputs here are required strings.
        tool = next((t for t in await self.list_tools() if t.name == name), None)
        if (not tool or arguments.keys() != tool.inputSchema["properties"].keys()
                or not all(isinstance(value, str) for value in arguments.values())):
            raise ValueError("Invalid Factory tool arguments")
        return await super().call_tool(name, arguments)


def server():
    host = os.environ.get("FACTORY_HOST", "")
    if not re.fullmatch(r"[a-z_][a-z0-9_-]*@[a-zA-Z0-9][a-zA-Z0-9.-]*", host):
        raise SystemExit("Set FACTORY_HOST to user@machine")
    tasks = os.environ.get("FACTORY_TASKS", "")
    allowed = tasks.split(",") if tasks else []
    if not set(allowed).issubset(agent.TASKS):
        raise SystemExit("Invalid FACTORY_TASKS")
    app = Factory("factory-jobs", log_level="WARNING")

    async def request(*args):
        try:
            return await asyncio.to_thread(agent.request, host, list(args))
        except (SystemExit, RecursionError, OSError, ValueError):
            raise ValueError("Factory request failed. Check status by original ID before retrying.") from None

    @app.tool(annotations=READ)
    async def factory_health() -> dict[str, Any]:
        """Read queue capacity, job counts and model configuration status."""
        data = await request("health")
        limit, counts, model = data["limit"], data["counts"], data.get("model_configured")
        if (type(limit) is not int or limit < 1 or type(model) is not bool
                or not counts.keys() <= STATES
                or any(type(n) is not int or n < 0 for n in counts.values())):
            raise ValueError("Invalid Factory health response")
        return {"limit": limit, "counts": counts, "model_configured": model}

    async def job(job_id, task=None):
        if not re.fullmatch("[a-z0-9][a-z0-9_-]{0,63}", job_id):
            raise ValueError("Invalid Factory job ID")
        if task is None:
            data = await request("get", job_id)
        else:
            digest = bool(re.fullmatch("[a-f0-9]{64}", job_id))
            if task not in allowed or digest != (task in ("inspect", "implement")):
                raise ValueError("Task not allowed or invalid approval digest")
            data = await request("submit", job_id, task)
        if data["state"] not in STATES:
            raise ValueError("Invalid Factory status. Reconcile by original ID.")
        return {key: data[key] for key in ("id", "task", "state")}

    @app.tool(annotations=READ)
    async def factory_get(job_id: str) -> dict[str, Any]:
        """Get a Factory job's ID, task and state without private artifacts."""
        return await job(job_id)

    if allowed:
        @app.tool(description="Submit once. Allowed tasks: " + ", ".join(allowed)
                  + ". For inspect/implement use the exact registered digest as job_id."
                  + " Reconcile by original ID before retrying.")
        async def factory_submit(job_id: str, task: Literal[*allowed]) -> dict[str, Any]:
            return await job(job_id, task)

    return app


if __name__ == "__main__":
    server().run(transport="stdio")

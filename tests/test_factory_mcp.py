"""Cross the actual stdio protocol boundary with no live SSH access."""

import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SCRIPT = Path(__file__).resolve().parents[1] / "service/factory_mcp.py"
DIGEST = "a" * 64


class StdioTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.log = directory / "log"
        self.reply = directory / "reply"
        stub = directory / "tailscale"
        stub.write_text(
            '#!/bin/sh\necho "$*" >> "$LOG"\n/bin/cat "$REPLY"\n'
        )
        stub.chmod(0o700)
        self.env = {
            "PATH": str(directory),
            "LOG": str(self.log),
            "REPLY": str(self.reply),
            "FACTORY_HOST": "operator@worker",
        }

    @asynccontextmanager
    async def session(self, tasks=""):
        params = StdioServerParameters(
            command=sys.executable,
            args=["-IB", str(SCRIPT)],
            env=self.env | {"FACTORY_TASKS": tasks},
        )
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            self.assertEqual((await client.initialize()).serverInfo.name, "factory-jobs")
            yield client

    def test_bad_configuration(self):
        for config in ({"FACTORY_HOST": "-bad"}, {"FACTORY_TASKS": "proof,other"}):
            result = subprocess.run(
                [sys.executable, "-IB", SCRIPT], stdin=subprocess.DEVNULL,
                env=self.env | config, capture_output=True, timeout=15, check=False,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(self.log.exists())

    async def test_read_only_and_redaction(self):
        async with self.session() as client:
            tools = (await client.list_tools()).tools
            self.assertEqual({t.name for t in tools}, {"factory_health", "factory_get"})
            self.assertTrue(all(t.annotations.readOnlyHint for t in tools))
            result = await client.call_tool("factory_submit", {"job_id": "demo", "task": "proof"})
            self.assertTrue(result.isError)
            self.assertFalse(self.log.exists())
            health = {"counts": {"succeeded": 2}, "limit": 1, "model_configured": False}
            self.reply.write_text(json.dumps(health | {"debug": "SECRET"}))
            result = await client.call_tool("factory_health")
            self.assertEqual(result.structuredContent, health)
            self.assertNotIn("SECRET", str(result))
            for invalid in (
                {"limit": True}, {"counts": {"SECRET": 3}},
                {"counts": {"queued": -1}}, {"model_configured": "SECRET"},
            ):
                self.reply.write_text(json.dumps(health | invalid))
                result = await client.call_tool("factory_health")
                self.assertTrue(result.isError)
                self.assertNotIn("SECRET", str(result))

    async def test_limited_submit_and_reconcile(self):
        async with self.session("proof,inspect") as client:
            tools = {t.name: t for t in (await client.list_tools()).tools}
            self.assertIn("factory_submit", tools)
            self.assertFalse(tools["factory_submit"].inputSchema["additionalProperties"])
            schema = tools["factory_submit"].inputSchema
            self.assertEqual(schema["properties"]["task"]["enum"], ["proof", "inspect"])
            for job_id, task in (("job", "preflight"), (DIGEST, "implement"), ("job", "inspect"),
                                 (DIGEST, "proof"), ("--help", "proof"), ("id; bad", "proof"),
                                 (123, "proof"), ("job", "unknown")):
                result = await client.call_tool("factory_submit", {"job_id": job_id, "task": task})
                self.assertTrue(result.isError)
            result = await client.call_tool("factory_submit", {"job_id": "job", "task": "proof", "host": "bad"})
            self.assertTrue(result.isError)
            self.assertFalse(self.log.exists())
            job = {"id": DIGEST, "task": "inspect", "state": "queued"}
            self.reply.write_text(json.dumps(job | {"events": ["SECRET"]}))
            result = await client.call_tool("factory_submit", {"job_id": DIGEST, "task": "inspect"})
            self.assertEqual(result.structuredContent, job)
            self.assertNotIn("SECRET", str(result))
            prefix = "ssh operator@worker python3 -I /opt/factory-jobs/service/client.py "
            self.assertEqual(self.log.read_text().splitlines(), [prefix + f"submit {DIGEST} inspect"])
            replies = ("SECRET", json.dumps(job | {"state": ["SECRET"]}),
                       json.dumps(job | {"task": {"SECRET": 1}}), json.dumps(job | {"state": "SECRET"}),
                       json.dumps(job | {"id": "other"}))
            for reply in replies:
                self.reply.write_text(reply)
                result = await client.call_tool("factory_get", {"job_id": DIGEST})
                self.assertTrue(result.isError)
                self.assertNotIn("SECRET", str(result))
            job["state"] = "succeeded"
            self.reply.write_text(json.dumps(job))
            result = await client.call_tool("factory_get", {"job_id": DIGEST})
            self.assertEqual(result.structuredContent, job)
            self.assertEqual(self.log.read_text().splitlines()[1:], [prefix + f"get {DIGEST}"] * (len(replies) + 1))

    async def test_no_retry_after_ambiguous_submit(self):
        async with self.session("preflight") as client:
            self.reply.write_text("invalid SECRET")
            result = await client.call_tool("factory_submit", {"job_id": "job", "task": "preflight"})
            self.assertTrue(result.isError)
            self.assertNotIn("SECRET", str(result))
            self.assertIn("original ID", str(result))
            self.assertEqual(len(self.log.read_text().splitlines()), 1)


if __name__ == "__main__":
    unittest.main()

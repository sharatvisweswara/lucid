"""Real SDK stdio transport checks, independent of pytest and root DB fixtures."""

import asyncio
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = Path(__file__).with_name("stdio_fixture.py")
TOOL_NAMES = {
    "document_understanding",
    "confirmed_document_connections",
    "ingest_url",
    "ingest_note",
    "list_documents",
    "search",
    "retrieve_chunks",
    "answer",
    "search_entities",
    "entity_documents",
    "merge_entities",
    "add_entity_alias",
    "remove_entity_alias",
    "entity_aliases",
    "document_entities",
    "document_links",
    "add_feed",
    "list_feeds",
    "list_mailboxes",
    "remove_feed",
}


class StdioTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="hermione-mcp-stdio-")
        self.env = {
            **os.environ,
            "PYTHONPATH": str(ROOT / "src"),
            "PYTHONDONTWRITEBYTECODE": "1",
            "HERMIONE_ENV_FILE": str(Path(self.temp.name) / "absent.env"),
        }
        self.process = await asyncio.create_subprocess_exec(
            sys.executable,
            str(FIXTURE),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=self.env,
            cwd=self.temp.name,
        )
        self.stderr = []
        self.stderr_lines = asyncio.Queue()

        async def read_stderr():
            async for line in self.process.stderr:
                self.stderr.append(line.decode())
                self.stderr_lines.put_nowait(line.decode())

        self.stderr_task = asyncio.create_task(read_stderr())
        self.other_messages = []
        result = await self.request(
            "initialize",
            {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": "hermione-stdio-test", "version": "1"},
            },
            request_id="init",
        )
        self.assertEqual(result["result"]["serverInfo"]["name"], "hermione")
        await self.send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    async def asyncTearDown(self):
        try:
            if self.process.returncode is None:
                self.process.stdin.close()
                try:
                    await asyncio.wait_for(self.process.wait(), 5)
                except TimeoutError:
                    self.process.kill()
                    await self.process.wait()
                    self.fail("MCP process did not exit within five seconds of EOF")
            self.assertEqual(self.process.returncode, 0, "".join(self.stderr))
            # Includes any late cancellation response; every line must still be protocol JSON.
            for line in (await self.process.stdout.read()).splitlines():
                self.assertEqual(json.loads(line)["jsonrpc"], "2.0")
            await self.stderr_task
            self.assertNotIn("MCP_TEST_UNEXPECTED_NETWORK", "".join(self.stderr))
        finally:
            self.temp.cleanup()

    async def send(self, message):
        self.process.stdin.write((json.dumps(message) + "\n").encode())
        await self.process.stdin.drain()

    async def request(self, method, params=None, request_id=1):
        data = {"jsonrpc": "2.0", "id": request_id, "method": method}
        if params is not None:
            data["params"] = params
        await self.send(data)
        while True:
            line = await asyncio.wait_for(self.process.stdout.readline(), 5)
            self.assertTrue(line, "MCP closed stdout: " + "".join(self.stderr))
            result = json.loads(line)
            self.assertEqual(result["jsonrpc"], "2.0")
            if result.get("id") == request_id:
                return result
            self.other_messages.append(result)

    async def marker(self, marker):
        async def find():
            while marker not in await self.stderr_lines.get():
                pass

        await asyncio.wait_for(find(), 5)

    def assert_text_result(self, response, text):
        self.assertEqual(
            response["result"],
            {
                "content": [{"type": "text", "text": text}],
                "structuredContent": {"result": text},
                "isError": False,
            },
        )

    async def test_discovery_matches_all_registered_schemas_and_empty_capabilities(self):
        child = await asyncio.create_subprocess_exec(
            sys.executable,
            str(FIXTURE),
            "inventory",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=self.env,
            cwd=self.temp.name,
        )
        stdout, stderr = await asyncio.wait_for(child.communicate(), 5)
        self.assertEqual(child.returncode, 0, stderr.decode())
        inventory = json.loads(stdout)
        tools = (await self.request("tools/list"))["result"]["tools"]
        self.assertEqual({t["name"] for t in tools}, TOOL_NAMES)
        # Full schemas/metadata come from existing registrations, without mirrored fixtures.
        self.assertEqual(tools, inventory["tools"])
        for tool in tools:
            self.assertIn("inputSchema", tool)
            self.assertEqual(tool["outputSchema"]["required"], ["result"])
            self.assertEqual(tool["outputSchema"]["properties"]["result"]["type"], "string")
        for method, key in (
            ("resources/list", "resources"),
            ("resources/templates/list", "resourceTemplates"),
            ("prompts/list", "prompts"),
        ):
            response = await self.request(method)
            self.assertEqual(response["result"][key], [])
        self.assertEqual(inventory["resources"], [])
        self.assertEqual(inventory["templates"], [])
        self.assertEqual(inventory["prompts"], [])

    async def test_confirmation_guards_preserve_full_result_before_service_import(self):
        for name, arguments, text in (
            (
                "merge_entities",
                {"source_id": 7, "target_id": 9},
                "Refusing entity merge: rerun with confirm=true after reviewing the exact IDs.",
            ),
            (
                "add_entity_alias",
                {"entity_id": 9, "name": "Alias"},
                "Refusing alias addition: rerun with confirm=true after reviewing the exact ID.",
            ),
            (
                "remove_entity_alias",
                {"entity_id": 9, "alias_id": 11},
                "Refusing alias removal: rerun with confirm=true after reviewing the exact IDs.",
            ),
        ):
            with self.subTest(name=name):
                response = await self.request("tools/call", {"name": name, "arguments": arguments})
                self.assert_text_result(response, text)

    async def test_existing_note_adapter_retains_success_envelope_and_default_title(self):
        response = await self.request(
            "tools/call",
            {
                "name": "ingest_note",
                "arguments": {"text": "fixture only"},
            },
            request_id="note-β",
        )
        self.assertEqual(response["id"], "note-β")
        self.assert_text_result(
            response, "Ingested note as document 00000000-0000-0000-0000-000000000123"
        )

    async def test_invalid_entity_types_and_unknown_tools_remain_sdk_errors(self):
        for value in ("7", True, 0):
            with self.subTest(value=value):
                result = await self.request(
                    "tools/call",
                    {
                        "name": "merge_entities",
                        "arguments": {"source_id": value, "target_id": 9, "confirm": True},
                    },
                )
                self.assertTrue(result["result"]["isError"])
                self.assertNotIn("structuredContent", result["result"])
        result = await self.request("tools/call", {"name": "not_a_tool", "arguments": {}})
        self.assertTrue(result["result"]["isError"])
        self.assertEqual((await self.request("ping", request_id=17))["result"], {})

    async def test_original_id_cancellation_stops_awaited_work_and_keeps_session(self):
        await self.send(
            {
                "jsonrpc": "2.0",
                "id": "slow-9",
                "method": "tools/call",
                "params": {"name": "search", "arguments": {"query": "slow"}},
            }
        )
        await self.marker("MCP_TEST_ENTERED")
        await self.send(
            {
                "jsonrpc": "2.0",
                "method": "notifications/cancelled",
                "params": {"requestId": "slow-9", "reason": "test"},
            }
        )
        await self.marker("MCP_TEST_STOPPED")
        self.assertEqual((await self.request("ping", request_id="after-cancel"))["result"], {})

    async def test_eof_during_awaited_work_exits_without_waiting_for_slow_service(self):
        await self.send(
            {
                "jsonrpc": "2.0",
                "id": "slow-eof",
                "method": "tools/call",
                "params": {"name": "search", "arguments": {"query": "slow"}},
            }
        )
        await self.marker("MCP_TEST_ENTERED")
        self.process.stdin.close()
        await asyncio.wait_for(self.process.wait(), 5)
        await self.marker("MCP_TEST_STOPPED")


if __name__ == "__main__":
    unittest.main()

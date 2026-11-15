"""Child-process fixture using the real MCP server; never opens DB/provider sockets."""

import asyncio
import importlib.abc
import json
import sys
from types import ModuleType, SimpleNamespace


def forbid_network(event, args):
    if event in {"socket.connect", "socket.getaddrinfo"}:
        print("MCP_TEST_UNEXPECTED_NETWORK", file=sys.stderr, flush=True)
        raise RuntimeError("network access is forbidden in the stdio fixture")


sys.addaudithook(forbid_network)


class NoBusinessImports(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname in {
            "hermione.db",
            "hermione.graph.service",
            "hermione.docs.service",
            "hermione.query.service",
            "hermione.ingest.service",
            "hermione.streams.service",
            "hermione.llm",
            "hermione.embed",
            "hermione.workers",
        }:
            raise RuntimeError(f"unexpected real service import in fixture: {fullname}")
        return None


sys.meta_path.insert(0, NoBusinessImports())

from hermione.mcp.server import main, mcp  # noqa: E402

if sys.argv[1:] == ["inventory"]:

    async def inventory():
        return {
            "tools": [
                t.model_dump(mode="json", exclude_none=True) for t in await mcp.list_tools()
            ],
            "resources": await mcp.list_resources(),
            "templates": await mcp.list_resource_templates(),
            "prompts": await mcp.list_prompts(),
        }

    print(json.dumps(asyncio.run(inventory())))
else:
    ingest = ModuleType("hermione.ingest.service")

    async def ingest_note(text, title=None):
        # Check that the existing adapter, rather than a mirrored tool, normalizes defaults.
        if title is not None:
            raise AssertionError("expected the adapter's empty title to become None")
        return SimpleNamespace(doc_id="00000000-0000-0000-0000-000000000123", failed=False)

    ingest.ingest_note = ingest_note
    sys.modules[ingest.__name__] = ingest
    query = ModuleType("hermione.query.service")

    async def search(*args, **kwargs):
        print("MCP_TEST_ENTERED", file=sys.stderr, flush=True)
        try:
            await asyncio.sleep(60)
            return []
        finally:
            print("MCP_TEST_STOPPED", file=sys.stderr, flush=True)

    query.search = search
    sys.modules[query.__name__] = query
    main()

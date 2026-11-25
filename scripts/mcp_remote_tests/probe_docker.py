"""Opt-in Compose/exec lifecycle probe using an already-local image, without ports/DB.

Run: python scripts/mcp_remote_tests/probe_docker.py --image <local-backend-image>
Creates one uniquely labeled container with network=none; removes only that container.
"""

import argparse
import asyncio
import json
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path

from test_stdio import TOOL_NAMES

ROOT = Path(__file__).resolve().parents[2]


def command(*args, check=True):
    return subprocess.run(args, check=check, capture_output=True, text=True, timeout=30)


async def send(process, message):
    process.stdin.write((json.dumps(message) + "\n").encode())
    await process.stdin.drain()


async def request(process, method, params=None, request_id=1):
    message = {"jsonrpc": "2.0", "id": request_id, "method": method}
    if params is not None:
        message["params"] = params
    await send(process, message)
    while True:
        raw = await asyncio.wait_for(process.stdout.readline(), 10)
        if not raw:
            raise AssertionError("exec closed MCP stdout unexpectedly")
        result = json.loads(raw)
        assert result["jsonrpc"] == "2.0"
        if result.get("id") == request_id:
            return result


async def initialize(process):
    await request(
        process,
        "initialize",
        {
            "protocolVersion": "2025-11-25",
            "capabilities": {},
            "clientInfo": {"name": "docker-exec-probe", "version": "1"},
        },
    )
    await send(process, {"jsonrpc": "2.0", "method": "notifications/initialized"})


async def lifecycle(bundle, compose, container):
    active = set()
    stderr_tasks = set()

    async def start(*argv):
        process = await asyncio.create_subprocess_exec(
            *argv,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        active.add(process)
        lines = asyncio.Queue()

        async def drain_stderr():
            async for line in process.stderr:
                lines.put_nowait(line.decode())

        task = asyncio.create_task(drain_stderr())
        stderr_tasks.add(task)
        return process, lines

    async def no_mcp_processes():
        for _ in range(50):
            top = await asyncio.to_thread(command, "docker", "top", container, "-eo", "pid,args")
            if "hermione-mcp" not in top.stdout and "/mcp-probe.py" not in top.stdout:
                return
            await asyncio.sleep(0.1)
        raise AssertionError("orphan MCP process after exec detach/EOF: " + top.stdout)

    async def slow_process():
        process, lines = await start(
            *compose,
            "exec",
            "-T",
            "--interactive",
            "api",
            "/app/.venv/bin/python",
            "/mcp-probe.py",
        )
        await initialize(process)
        await send(
            process,
            {
                "jsonrpc": "2.0",
                "id": "slow",
                "method": "tools/call",
                "params": {"name": "search", "arguments": {"query": "slow"}},
            },
        )

        async def entered():
            while "MCP_TEST_ENTERED" not in await lines.get():
                pass

        await asyncio.wait_for(entered(), 10)
        return process

    try:
        process, _ = await start(str(bundle / "mcp-stdio.sh"))
        await initialize(process)
        tools = (await request(process, "tools/list"))["result"]["tools"]
        assert {tool["name"] for tool in tools} == TOOL_NAMES
        refusal = (
            await request(
                process,
                "tools/call",
                {
                    "name": "merge_entities",
                    "arguments": {"source_id": 7, "target_id": 9},
                },
            )
        )["result"]
        assert "confirm=true" in refusal["structuredContent"]["result"]
        assert refusal["content"][0]["text"] == refusal["structuredContent"]["result"]
        process.stdin.close()
        assert await asyncio.wait_for(process.wait(), 10) == 0
        assert await process.stdout.read() == b""
        await no_mcp_processes()
        print("PASS: actual launcher/Compose exec discovery, refusal, pure stdout and idle EOF")

        process = await slow_process()
        process.stdin.close()
        assert await asyncio.wait_for(process.wait(), 10) == 0
        await no_mcp_processes()
        print("PASS: Compose exec EOF while existing search awaits a service double")

        process = await slow_process()
        process.kill()  # Drop the local exec attachment, without signaling the container.
        await asyncio.wait_for(process.wait(), 10)
        await no_mcp_processes()
        print("PASS: abrupt local Compose exec client kill left no MCP process")
    finally:
        for process in active:
            if process.returncode is None:
                process.kill()
                await process.wait()
        for task in stderr_tasks:
            task.cancel()
        await asyncio.gather(*stderr_tasks, return_exceptions=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True)
    args = parser.parse_args()
    image = json.loads(command("docker", "image", "inspect", args.image).stdout)[0]
    token = "hermione-mcp-probe-" + uuid.uuid4().hex[:12]
    with tempfile.TemporaryDirectory(prefix="hermione-mcp-docker-") as directory:
        bundle = Path(directory)
        shutil.copy2(ROOT / "scripts/mcp-stdio.sh", bundle)
        shutil.copy2(Path(__file__).with_name("stdio_fixture.py"), bundle / "mcp-probe.py")
        (bundle / "release.env").write_text(f"HERMIONE_PROJECT={token}\n")
        (bundle / "operator.env").write_text("# No credentials in this fixture.\n")
        (bundle / "compose.yaml").write_text(
            json.dumps(
                {
                    "services": {
                        "api": {
                            "image": image["Id"],
                            "pull_policy": "never",
                            "container_name": token,
                            "network_mode": "none",
                            "labels": {"hermione.mcp-probe": token},
                            "entrypoint": ["/app/.venv/bin/python"],
                            "command": ["-c", "import time; time.sleep(600)"],
                            "volumes": [
                                {
                                    "type": "bind",
                                    "source": str(bundle / "mcp-probe.py"),
                                    "target": "/mcp-probe.py",
                                    "read_only": True,
                                }
                            ],
                        }
                    }
                }
            )
        )
        compose = [
            "docker",
            "compose",
            "--project-directory",
            str(bundle),
            "--env-file",
            str(bundle / "release.env"),
            "--env-file",
            str(bundle / "operator.env"),
            "--file",
            str(bundle / "compose.yaml"),
            "--project-name",
            token,
        ]
        print(f"Image: {image['Id']} ({image['Architecture']}); own fixture: {token}")
        try:
            command(*compose, "up", "-d", "--no-build", "--pull", "never", "api")
            container = json.loads(command("docker", "inspect", token).stdout)[0]
            assert container["Config"]["Labels"]["hermione.mcp-probe"] == token
            assert container["HostConfig"]["NetworkMode"] == "none"
            assert not container["HostConfig"]["PortBindings"]
            version = command(
                "docker",
                "exec",
                token,
                "/app/.venv/bin/python",
                "-c",
                "import importlib.metadata; print(importlib.metadata.version('mcp'))",
            )
            print("Container MCP SDK:", version.stdout.strip())
            asyncio.run(lifecycle(bundle, compose, token))
        finally:
            inspected = command("docker", "inspect", token, check=False)
            if inspected.returncode == 0:
                owned = json.loads(inspected.stdout)[0]
                if owned["Config"]["Labels"].get("hermione.mcp-probe") != token:
                    raise RuntimeError("refusing to remove a container without this probe's label")
                command("docker", "rm", "--force", owned["Id"])
                print("Removed own fixture container; no volumes, networks or ports created.")


if __name__ == "__main__":
    main()

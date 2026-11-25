"""Opt-in native loopback SSH acceptance; no downloads, DB, providers or user config.

Run with Python 3.11+: python3 scripts/mcp_remote_tests/probe_ssh.py --image LOCAL_IMAGE
Requires native /usr/sbin/sshd supporting unprivileged public-key authentication,
ssh, ssh-keygen, Docker and Compose. Fails rather than changing system SSH setup.
All daemon, key, known-host, bundle and container state belongs to this invocation.
"""

import argparse
import asyncio
import getpass
import json
import os
import shlex
import shutil
import signal
import socket
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

from probe_docker import ROOT, command, initialize, request, send
from test_stdio import TOOL_NAMES


class SSHFixture:
    def __init__(self, base):
        self.base = base
        self.daemon = None
        self.log = None
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]
        for name in ("host", "client", "wrong-host"):
            command("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(base / name))
        (base / "authorized_keys").write_text((base / "client.pub").read_text())
        (base / "authorized_keys").chmod(0o600)
        for filename, key in (("known_hosts", "host"), ("changed_hosts", "wrong-host")):
            (base / filename).write_text(
                f"[127.0.0.1]:{self.port} " + (base / f"{key}.pub").read_text()
            )
        (base / "unknown_hosts").touch()
        self.record = base / "docker-argv.jsonl"
        self.bin = base / "bin"
        self.bin.mkdir()
        docker = shutil.which("docker")
        # Only fixture Compose argv and owned process IDs are recorded; never environment/keys.
        wrapper = self.bin / "docker"
        wrapper.write_text(
            "#!/usr/bin/python3\nimport json,os,sys\n"
            f"with open({str(self.record)!r}, 'a') as f:\n"
            " f.write(json.dumps({'argv':sys.argv[1:],'pid':os.getpid(),"
            "'ppid':os.getppid(),'tty':os.isatty(0) or os.isatty(1),"
            "'ssh_tty':bool(os.environ.get('SSH_TTY'))})+'\\n')\n"
            f"os.execv({docker!r}, [{docker!r}]+sys.argv[1:])\n"
        )
        wrapper.chmod(0o700)
        config = base / "sshd_config"
        # Retain compiled security defaults (PAM/StrictModes); no system config includes.
        config.write_text(
            f"Port {self.port}\nListenAddress 127.0.0.1\nHostKey {base}/host\n"
            f"PidFile {base}/sshd.pid\nAuthorizedKeysFile {base}/authorized_keys\n"
            f"AllowUsers {getpass.getuser()}\nAuthenticationMethods publickey\n"
            "PasswordAuthentication no\nKbdInteractiveAuthentication no\n"
            "AllowTcpForwarding no\nAllowAgentForwarding no\nX11Forwarding no\nPermitTTY no\n"
            "LogLevel VERBOSE\n"
            f"SetEnv PATH={self.bin}:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin\n"
            "SetEnv COMPOSE_PROJECT_NAME=wrong-ambient-project\n"
        )
        command("/usr/sbin/sshd", "-t", "-f", str(config))
        self.log = (base / "sshd.log").open("w")
        self.daemon = subprocess.Popen(
            ["/usr/sbin/sshd", "-D", "-e", "-f", str(config)],
            stdout=subprocess.DEVNULL,
            stderr=self.log,
        )
        for _ in range(30):
            if self.daemon.poll() is not None:
                self.close()
                raise RuntimeError("unprivileged sshd exited: " + (base / "sshd.log").read_text())
            if "Server listening on 127.0.0.1" in (base / "sshd.log").read_text():
                break
            time.sleep(0.05)
        else:
            self.close()
            raise RuntimeError("unprivileged sshd did not listen within 1.5 seconds")

    def argv(self, remote, hosts="known_hosts", key="client"):
        return [
            "/usr/bin/ssh",
            "-F",
            "/dev/null",
            "-T",
            "-a",
            "-x",
            "-o",
            "BatchMode=yes",
            "-o",
            "StrictHostKeyChecking=yes",
            "-o",
            "ClearAllForwardings=yes",
            "-o",
            "ConnectTimeout=3",
            "-o",
            "ServerAliveInterval=15",
            "-o",
            "ServerAliveCountMax=3",
            "-o",
            "IdentitiesOnly=yes",
            "-o",
            "IdentityAgent=none",
            "-o",
            "IdentityFile=none",
            "-o",
            "GlobalKnownHostsFile=/dev/null",
            "-o",
            f"UserKnownHostsFile={self.base / hosts}",
            "-i",
            str(self.base / key),
            "-p",
            str(self.port),
            f"{getpass.getuser()}@127.0.0.1",
            remote,
        ]

    def close(self):
        if self.daemon is not None and self.daemon.poll() is None:
            self.daemon.terminate()
            self.daemon.wait(timeout=5)
        if self.log is not None:
            self.log.close()


async def lifecycle(ssh, bundle, container, guarded):
    active = []
    readers = []

    async def start():
        proc = await asyncio.create_subprocess_exec(
            *ssh.argv(shlex.quote(str(bundle / "mcp-stdio.sh"))),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        active.append(proc)
        lines = asyncio.Queue()

        async def stderr():
            async for line in proc.stderr:
                text = line.decode()
                assert "MCP_TEST_UNEXPECTED_NETWORK" not in text, text
                lines.put_nowait(text)

        readers.append(asyncio.create_task(stderr()))
        await initialize(proc)
        return proc, lines

    async def count(expected):
        for _ in range(50):
            top = await asyncio.to_thread(
                command, "docker", "top", container, "-eo", "pid,rss,args"
            )
            pids = [
                line for line in top.stdout.splitlines() if "/app/.venv/bin/hermione-mcp" in line
            ]
            if len(pids) == expected:
                if expected == 2:
                    print(
                        "Two MCP process RSS (KiB):", [int(p.split()[1]) for p in pids], flush=True
                    )
                return
            await asyncio.sleep(0.1)
        raise AssertionError(f"expected {expected} MCP processes, observed {top.stdout}")

    async def healthy():
        result = await asyncio.to_thread(
            command,
            "docker",
            "exec",
            container,
            "/app/.venv/bin/python",
            "-c",
            "import urllib.request,json; "
            "assert json.load(urllib.request.urlopen('http://127.0.0.1:8000/api/health/live',timeout=2))"
            "=={'status':'alive'}",
        )
        assert result.returncode == 0

    async def finish(proc, killed=False):
        if not killed:
            proc.stdin.close()
        code = await asyncio.wait_for(proc.wait(), 10)
        assert code != 0 if killed else code == 0, code
        for line in (await proc.stdout.read()).splitlines():
            assert json.loads(line)["jsonrpc"] == "2.0", line

    async def marker(lines, value):
        async def find():
            while value not in await lines.get():
                pass

        await asyncio.wait_for(find(), 10)

    async def slow():
        proc, lines = await start()
        await send(
            proc,
            {
                "jsonrpc": "2.0",
                "id": "slow-original-β",
                "method": "tools/call",
                "params": {"name": "search", "arguments": {"query": "slow"}},
            },
        )
        await marker(lines, "MCP_TEST_ENTERED")
        return proc, lines

    try:
        if not guarded:
            proc, _ = await start()
            baseline = json.loads(
                (
                    await asyncio.to_thread(
                        command,
                        "docker",
                        "exec",
                        container,
                        "/app/.venv/bin/python",
                        "/probe/stdio_fixture.py",
                        "inventory",
                    )
                ).stdout
            )
            tools = (await request(proc, "tools/list"))["result"]["tools"]
            assert {tool["name"] for tool in tools} == TOOL_NAMES
            assert tools == baseline["tools"]
            for method, key in (
                ("resources/list", "resources"),
                ("resources/templates/list", "resourceTemplates"),
                ("prompts/list", "prompts"),
            ):
                assert (await request(proc, method))["result"][key] == []
            for name, args, text in (
                (
                    "merge_entities",
                    {"source_id": 7, "target_id": 9},
                    "Refusing entity merge: rerun with confirm=true "
                    "after reviewing the exact IDs.",
                ),
                (
                    "add_entity_alias",
                    {"entity_id": 9, "name": "Alias"},
                    "Refusing alias addition: rerun with confirm=true "
                    "after reviewing the exact ID.",
                ),
                (
                    "remove_entity_alias",
                    {"entity_id": 9, "alias_id": 11},
                    "Refusing alias removal: rerun with confirm=true "
                    "after reviewing the exact IDs.",
                ),
            ):
                result = (await request(proc, "tools/call", {"name": name, "arguments": args}))[
                    "result"
                ]
                assert result == {
                    "content": [{"type": "text", "text": text}],
                    "structuredContent": {"result": text},
                    "isError": False,
                }
            invalid = (
                await request(
                    proc,
                    "tools/call",
                    {
                        "name": "merge_entities",
                        "arguments": {"source_id": "7", "target_id": 9},
                    },
                )
            )["result"]
            assert invalid["isError"] and "structuredContent" not in invalid
            await finish(proc)
            await count(0)
            print(
                f"PASS: real released entrypoint, all {len(TOOL_NAMES)} schemas, empty lists, "
                "three refusal envelopes, SDK error, idle EOF",
                flush=True,
            )

            before = ssh.record.read_text()
            rejected = await asyncio.to_thread(
                command,
                *ssh.argv(shlex.quote(str(bundle / "mcp-stdio.sh")) + " --help"),
                check=False,
            )
            assert rejected.returncode == 64 and not rejected.stdout
            assert "takes no arguments" in rejected.stderr
            assert ssh.record.read_text() == before
            print("PASS: extra remote launcher argument refused before Docker", flush=True)

        first, _ = await start()
        second, _ = await start()
        await count(2)
        await finish(first)
        await count(1)
        assert (await request(second, "ping", request_id="survivor"))["result"] == {}
        await healthy()
        await finish(second)
        await count(0)
        print(
            "PASS: two independent SSH MCP processes; close one, survivor pings; "
            "API liveness retained",
            flush=True,
        )

        if guarded:
            proc, _ = await start()
            text = "Ingested note as document 00000000-0000-0000-0000-000000000123"
            result = (
                await request(
                    proc,
                    "tools/call",
                    {
                        "name": "ingest_note",
                        "arguments": {"text": "fixture only"},
                    },
                    request_id="note-β",
                )
            )["result"]
            assert result == {
                "content": [{"type": "text", "text": text}],
                "structuredContent": {"result": text},
                "isError": False,
            }
            await finish(proc)
            await count(0)
            proc, lines = await slow()
            await send(
                proc,
                {
                    "jsonrpc": "2.0",
                    "method": "notifications/cancelled",
                    "params": {"requestId": "slow-original-β", "reason": "test"},
                },
            )
            await marker(lines, "MCP_TEST_STOPPED")
            assert (await request(proc, "ping", request_id="after-cancel"))["result"] == {}
            await finish(proc)
            await count(0)
            print(
                "PASS: guarded capture result/stdout, original-ID cancellation, "
                "same-session recovery",
                flush=True,
            )

            proc, _ = await slow()
            await finish(proc)
            await count(0)
            await healthy()
            print(
                "PASS: active EOF cancels guarded awaited service and removes remote MCP process",
                flush=True,
            )

            proc, _ = await slow()
            proc.kill()  # Only the SSH child created by this invocation.
            await finish(proc, killed=True)
            await count(0)
            await healthy()
            print(
                "PASS: abrupt local SSH SIGKILL removes remote MCP process; API remains alive",
                flush=True,
            )

            proc, _ = await slow()
            record = json.loads(ssh.record.read_text().splitlines()[-1])
            parent = record["ppid"]
            # Prove this exact server-side process belongs to our daemon before signaling.
            assert parent != ssh.daemon.pid
            ancestor = parent
            for _ in range(6):
                identity = command("ps", "-p", str(ancestor), "-o", "ppid=,comm=").stdout.split()
                assert "sshd" in identity[1], identity
                ancestor = int(identity[0])
                if ancestor == ssh.daemon.pid:
                    break
            else:
                raise AssertionError("server SSH child is not descended from our daemon")
            os.kill(parent, signal.SIGKILL)
            await finish(proc, killed=True)
            await count(0)
            await healthy()
            print(
                "PASS: abrupt owned server SSH child SIGKILL removes MCP process; "
                "API remains alive",
                flush=True,
            )

        proc, _ = await start()
        assert (await request(proc, "ping", request_id=401))["result"] == {}
        await finish(proc)
        await count(0)
        await healthy()
        print("PASS: fresh authenticated reconnect after disconnect cases", flush=True)
    finally:
        for proc in active:
            if proc.returncode is None:
                proc.kill()
                await asyncio.wait_for(proc.wait(), 5)
        for reader in readers:
            if not reader.done():
                reader.cancel()
        results = await asyncio.gather(*readers, return_exceptions=True)
        for result in results:
            if isinstance(result, Exception):
                raise result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True)
    args = parser.parse_args()
    if os.geteuid() == 0:
        raise RuntimeError("run as an unprivileged operator, never root")
    image = json.loads(command("docker", "image", "inspect", args.image).stdout)[0]
    print(f"Image: {image['Id']} ({image['Os']}/{image['Architecture']})", flush=True)
    print("OCI labels:", json.dumps(image["Config"].get("Labels"), sort_keys=True), flush=True)
    token = "hermione-mcp-ssh-" + uuid.uuid4().hex[:12]
    ssh = None
    with tempfile.TemporaryDirectory(prefix="hermione-mcp-ssh-") as directory:
        base = Path(directory).resolve()
        bundle = base / "bundle with spaces"
        bundle.mkdir()
        shutil.copy2(ROOT / "scripts/mcp-stdio.sh", bundle)
        shutil.copy2(Path(__file__).with_name("stdio_fixture.py"), base / "stdio_fixture.py")
        # The guarded phase replaces only this disposable container's console script.
        entrypoint = base / "guarded-mcp"
        entrypoint.write_text(
            "#!/app/.venv/bin/python\n"
            "exec(compile(open('/probe/stdio_fixture.py').read(), "
            "'/probe/stdio_fixture.py', 'exec'))\n"
        )
        entrypoint.chmod(0o755)
        (bundle / "release.env").write_text(f"HERMIONE_PROJECT={token}\n")
        (bundle / "operator.env").write_text(
            "# No credentials, database or provider in this fixture.\n"
        )
        service = {
            "image": image["Id"],
            "pull_policy": "never",
            "container_name": token,
            "network_mode": "none",
            "labels": {"hermione.mcp-ssh-probe": token},
            "entrypoint": ["/app/.venv/bin/python"],
            "command": [
                "-m",
                "uvicorn",
                "hermione.api.app:app",
                "--host",
                "127.0.0.1",
                "--port",
                "8000",
                "--lifespan",
                "off",
            ],
            "volumes": [
                {
                    "type": "bind",
                    "source": str(base / "stdio_fixture.py"),
                    "target": "/probe/stdio_fixture.py",
                    "read_only": True,
                }
            ],
        }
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
        try:
            ssh = SSHFixture(base)
            print(
                "PASS: unprivileged native sshd, task-private keys, "
                "loopback-only dynamic listener",
                flush=True,
            )
            for hosts, key, expected in (
                ("unknown_hosts", "client", "Host key verification failed"),
                ("changed_hosts", "client", "Host key verification failed"),
                ("known_hosts", "missing-client", "Permission denied"),
            ):
                result = command(*ssh.argv("true", hosts=hosts, key=key), check=False)
                assert result.returncode == 255 and not result.stdout, (
                    result.returncode,
                    result.stdout,
                )
                assert expected in result.stderr, result.stderr
            assert not ssh.record.exists()
            print(
                "PASS: unknown host, changed host and missing client key "
                "fail noninteractively, no protocol stdout",
                flush=True,
            )
            for guarded in (False, True):
                if guarded:
                    service["volumes"].append(
                        {
                            "type": "bind",
                            "source": str(entrypoint),
                            "target": "/app/.venv/bin/hermione-mcp",
                            "read_only": True,
                        }
                    )
                (bundle / "compose.yaml").write_text(json.dumps({"services": {"api": service}}))
                command(*compose, "up", "-d", "--no-build", "--pull", "never", "api")
                own = json.loads(command("docker", "inspect", token).stdout)[0]
                assert own["Config"]["Labels"]["hermione.mcp-ssh-probe"] == token
                assert own["HostConfig"]["NetworkMode"] == "none"
                assert not own["HostConfig"]["PortBindings"]
                for _ in range(30):
                    ready = command(
                        "docker",
                        "exec",
                        token,
                        "/app/.venv/bin/python",
                        "-c",
                        "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health/live',timeout=1)",
                        check=False,
                    )
                    if ready.returncode == 0:
                        break
                    time.sleep(0.1)
                else:
                    raise RuntimeError("isolated API liveness did not start")
                version = command(
                    "docker",
                    "exec",
                    token,
                    "/app/.venv/bin/python",
                    "-c",
                    "import importlib.metadata; print(importlib.metadata.version('mcp'))",
                )
                phase = (
                    "guarded service double" if guarded else "unaltered released MCP entrypoint"
                )
                print(
                    f"Phase: {phase}; SDK {version.stdout.strip()}",
                    flush=True,
                )
                asyncio.run(lifecycle(ssh, bundle, token, guarded))
            records = [json.loads(line) for line in ssh.record.read_text().splitlines()]
            for record in records:
                assert record["argv"] == [
                    *compose[1:],
                    "exec",
                    "-T",
                    "--interactive",
                    "api",
                    "/app/.venv/bin/hermione-mcp",
                ]
                assert not record["tty"] and not record["ssh_tty"]
            print(
                f"PASS: {len(records)} SSH launcher calls retained "
                "exact pinned Compose argv, no PTY",
                flush=True,
            )
        finally:
            if ssh is not None:
                ssh.close()
            inspected = command("docker", "inspect", token, check=False)
            if inspected.returncode == 0:
                own = json.loads(inspected.stdout)[0]
                if own["Config"]["Labels"].get("hermione.mcp-ssh-probe") != token:
                    raise RuntimeError("refusing cleanup without exact ownership label")
                command("docker", "rm", "--force", own["Id"])
                assert command("docker", "inspect", token, check=False).returncode != 0
            print(
                "Removed only owned container/sshd; temporary keys/bundle removed on exit; "
                "no DB, provider, published port or user SSH changes.",
                flush=True,
            )


if __name__ == "__main__":
    main()

# M4 native loopback SSH acceptance — 2026-11-15

## Outcome

Bounded authenticated SSH/MCP transport acceptance passed on the user's selected
current M4 Mac, using the **final full frozen arm64 backend build**. This advances
D5 beyond local stdio/Compose-only evidence. It does not certify another physical
host, production Remote Login, real DB/parser/provider disconnect cleanup or the
Claude Desktop/Cursor user interfaces. D5 remains open for those checks.

No launcher or SDK lifecycle defect was demonstrated. No application, launcher,
deployment or configuration correction was needed in this worker's scope.

## Identity and reproduction

| Item | Observed value |
|---|---|
| Host | Apple M4 Pro MacBook Pro, macOS 26.5.1, arm64 |
| Native SSH | OpenSSH_10.2p1 / LibreSSL 3.3.6; `/usr/sbin/sshd` as uid 501 |
| Container runtime, subsequently verified | Podman Engine 6.0.2 / Fedora 44 arm64 VM, Docker CLI 28.1.1 / Compose 2.35.1; not Docker Desktop |
| Local backend tag | `hermione-m4-release-backend:a73c0ae` |
| Exact backend image ID | `sha256:86f84046bab5e7d6bf4ada086665f4dd2da0277976e7bad03e32d486dda628df` |
| Platform / MCP SDK | linux/arm64 / 1.27.1 |
| OCI revision | `a73c0ae0d02fae72dfd40cbb4fbfb1e76b5f4dc8` |
| OCI source / version | `https://github.com/sharatvisweswara/hermione` / `v0.1.0-rc.1` |
| Copied launcher SHA-256 | `aaf19b64e89bc4fd25667e78313b57c51cc496176a6ee53f8f0bc950e38045d6` |
| Host test runner | Standard-library Python 3.15.0; probe requires Python 3.11+ |
| Claude Desktop | Installed bundle version read only: 5.11492.5; not launched |
| Cursor | Standard `/Applications/Cursor.app` bundle unavailable; no version/UI claim |

The coordinator supplied the full-build tag after the build worker committed its
clean source tree. The exact image ID and labels above were inspected before
testing. The older `hermione-d3-bundle-smoke-api:latest` image was not used for
this final run. Local OCI labels do not establish publication or GHCR privacy;
no registry or GitHub mutation was performed. The distribution destination remains
personal `sharatvisweswara/hermione`, with private packages required.

With that image already loaded, from the repository root:

```sh
python3 scripts/mcp_remote_tests/probe_ssh.py \
  --image hermione-m4-release-backend:a73c0ae
ruff check scripts/mcp_remote_tests/probe_ssh.py
ruff format --check scripts/mcp_remote_tests/probe_ssh.py
```

The probe exited 0. It uses no third-party host Python dependencies and never
builds, pulls or downloads an image or package. SSH operations and Docker
commands have explicit timeouts; protocol reads/process exits have ten-second
bounds and MCP disappearance is polled at most 50 times with 0.1-second spacing
between bounded `docker top` calls. These are test bounds, not a real-network
loss detection SLA or provider cancellation guarantee.

The existing standalone launcher/stdio regression suite also passed all 11
checks in 3.790 seconds using the already-installed locked SDK environment:

```sh
PYTHONDONTWRITEBYTECODE=1 \
  /Users/sharat/orca/workspaces/hermione/hermione-d0-connection/.venv/bin/python \
  -m unittest discover -s scripts/mcp_remote_tests -v
```

Ruff lint/format, changed-document local links and `git diff --check` passed.
The Docker label query found no remaining SSH probe fixture containers.

## Isolated fixture

An initial feasibility check successfully authenticated to a native unprivileged
`/usr/sbin/sshd` on a dynamically allocated 127.0.0.1 port. No privileged system
setup or container SSH alternative was required. The macOS daemon emitted a
nonfatal BSM audit permission diagnostic; public-key authentication and command
execution succeeded. Compiled security defaults were retained; no PAM/system
files, Remote Login setting or authentication security check was relaxed.

The reproducible probe generates unique host, client and alternate-host test keys
in a private temporary directory. Authorized keys, daemon config, PID/log files,
known_hosts and changed/unknown-host fixtures are also temporary. SSH uses
`-F /dev/null`, `BatchMode=yes`, `StrictHostKeyChecking=yes`,
`GlobalKnownHostsFile=/dev/null`, a task-only `UserKnownHostsFile`,
`IdentitiesOnly=yes`, `IdentityAgent=none` and `IdentityFile=none` plus the explicit
task client key. Missing-key tests therefore cannot fall back to existing private
keys or agents. No passwords or key contents appear in protocol/output logs.
The server disables PTYs, TCP/agent/X11 forwarding and password/interactive
authentication. Nothing listens beyond loopback.

The actual unchanged `scripts/mcp-stdio.sh` is copied beside isolated
`release.env`, `operator.env` and `compose.yaml`, under a path containing spaces.
The project is unique, and an intentionally conflicting ambient Compose project
tests the launcher's explicit project selection. A task-private Docker shim
records only Compose argv, process ownership and PTY flags before executing the
real Docker CLI. This preserves actual Compose exec and protocol streams.

Only one uniquely labeled API fixture container is created at a time, pinned by
the inspected image ID with `pull_policy: never`, `network_mode: none`, no
published ports, no persistent volumes and read-only test bind mounts. It runs
the real FastAPI app through Uvicorn, bound to container-local loopback, with
`--lifespan off` to avoid opening the queue/database. The dependency-free
`/api/health/live` endpoint is checked via `docker exec`; readiness is not claimed.
No shared service, inference endpoint or database (including shared port 19432)
is contacted or reset.

Two phases distinguish released code from controlled service behavior:

1. The image's unchanged `/app/.venv/bin/hermione-mcp` performs discovery,
   refusals/validation, two-session isolation and idle EOF through actual SSH
   and the copied launcher. Full discovery metadata/schemas are compared with
   direct enumeration of the same image's existing FastMCP registrations.
2. The fixture container is recreated with the existing guarded
   `stdio_fixture.py` mounted through a tiny task-only console-script wrapper
   at `/app/.venv/bin/hermione-mcp`. The actual launcher, SSH, Compose and real
   MCP server/SDK remain in use. Only note/search service behavior is doubled;
   real business-service imports and network access are explicitly forbidden.
   This phase supplies deterministic slow awaited work and a harmless capture
   result without consuming a model or database.

## Passed evidence

| Check | Result |
|---|---|
| Unknown host key | Exit 255, host verification failure, empty stdout, no prompt |
| Changed host key | Exit 255, host verification failure, empty stdout, no prompt |
| Missing client key | Exit 255, permission denied, empty stdout, no password/key fallback |
| Discovery | All 18 names, descriptions and complete input/output schemas structurally equal to image registrations |
| Other discovery surfaces | Empty resource, resource-template and prompt lists preserved |
| Confirmation | All three curation refusal texts, text blocks, structured results and `isError=false` retained |
| SDK validation | Invalid exact-ID type retains SDK error envelope without structured success |
| Fixed invocation | All 12 launcher calls matched pinned Compose/project/files, `exec -T --interactive api /app/.venv/bin/hermione-mcp` |
| Extra launcher argument | Exit 64, empty stdout, refused before Docker invocation |
| Protocol purity | Every observed stdout line was MCP JSON; no PTY or `SSH_TTY` at the launcher hop |
| Two real sessions | Exactly two MCP processes; closing one leaves one process and a working survivor ping |
| Idle EOF | Exit 0; no remaining MCP process |
| Guarded capture | Existing note adapter retains default-title behavior, original Unicode request ID and exact success envelope |
| Original-ID cancellation | Slow search stops; the same SSH session pings afterward |
| Active EOF | Exits without waiting for the 60-second double; no remaining MCP process |
| Local SSH SIGKILL | Only owned local client killed; no remote MCP process remains |
| Server SSH SIGKILL | Exact owned session child killed after SSH ancestry verification; no remote MCP process remains |
| API survival | Isolated real API liveness survives session close, active EOF and both kill cases |
| Reconnect | Fresh authenticated session initializes and pings after disconnect cases |
| Cleanup | Exact label checked before container removal; owned daemon stopped; temporary keys/bundle removed |

Two real-entrypoint idle MCP processes used 69,352 and 69,368 KiB RSS; guarded
processes used 69,312 and 69,352 KiB. This measures only this image/runtime at
idle, without DB pools or real service/model imports, and is not a parsing or
inference resource budget. No fixture DB connections exist to measure or clean.
Process assertions inspect only the uniquely owned container; signaling is
restricted to subprocess handles or an exact server PID proven to descend from
the task's SSH daemon. No broad-name process kill is used.

During probe development, the ownership assertion was adapted for macOS's extra
`sshd-session` ancestry and expected bundle paths were resolved physically to
account for `/var` versus `/private/var`. Both were fixture assertion issues;
neither required changing the launcher, server or SDK. The complete final run
passed, including server-side termination and exact argv checks.

## Remaining acceptance and operator decisions

- **Second physical client:** test the selected server over the intended private
  network from another Mac, using its independently verified host key and
  noninteractive operator identity. Loopback SSH cannot establish firewall,
  sleep/host shutdown, actual network-loss or GUI key-agent behavior.
- **Production access setup:** choose/configure the intended operator SSH access
  and installed bundle path separately. This probe does not enable or validate
  macOS Remote Login, reuse existing private keys, install authorized keys or
  change any user's known_hosts/config.
- **Actual Claude and Cursor UI:** with authorized client configuration and exact
  installed versions, discover all tools and exercise capture/search/retrieval/
  answer, bounded slow-call UI/timeout/cancel behavior, concurrent clients and
  reconnect. An installed Claude version and raw JSON-RPC SSH tests do not
  certify either UI. No desktop app was launched or configured here.
- **Real-work disconnects:** in a dedicated disposable test database, measure DB
  pools during two-client work and verify connection release; include real
  provider waits, synchronous parsing, late cancellation and after-commit
  response loss. Awaited-double cancellation does not guarantee provider-side
  cancellation, thread-parser termination or rollback. No tool is replayed
  automatically after reconnect.
- **Released installation:** private personal GHCR publication/access and a clean
  released-bundle install remain the release coordinator's separate acceptance
  work. This worker made no publication, GitHub mutation or app/system change.

The probe, evidence and MCP documentation are committed locally without a push.

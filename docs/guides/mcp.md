# MCP Server

Hermione exposes 18 tools through the existing Python MCP stdio server, with
no resources or prompts. For an independent Mac client, the first private
connection path launches that server inside the installed backend container
through SSH. The client needs SSH and its desktop app; it needs no Hermione,
Python SDK, Postgres credentials or model runtime.

The launcher and local transport checks are implemented. D3 bundle inclusion
passed in `9021c94`, preserving launcher bytes, mode 0755 and payload checksums.
Native authenticated loopback SSH on the selected M4 Mac passed against the
full frozen arm64 build on 2026-11-15, including two sessions, strict host/key
failures and bounded disconnect cleanup. See [the run evidence](../history/server-m4-ssh-2026-11-15.md).
Separate-host use, real DB/parser/provider disconnect cleanup and Claude
Desktop/Cursor UI certification remain acceptance work.
See [the architecture and evidence](../architecture/remote-mcp.md) for the full
contract, HTTP alternatives and remaining checks.

## Private server connection

The server must already be installed, configured and running through D3's
operator deployment path. The release artifact must install `mcp-stdio.sh`
**beside** `release.env`, `operator.env` and `compose.yaml`, for example at
`/opt/hermione/mcp-stdio.sh`. The D3 packager includes it in that layout.
Keep the launcher/config directory writable only by the
operator; make the launcher executable. Do not install it under a separate
`bin` directory or run a symlink from elsewhere: it locates its adjacent files
from its invocation path.

The launcher rejects arguments, requires all three files, reads exactly one
literal `HERMIONE_PROJECT=<name>` from `release.env`, and pins that project
explicitly. Project names must start with a lowercase letter/digit and contain
only lowercase letters, digits, `_` or `-`; quoting, expansion and duplicate
assignments are refused. Env files are never sourced as shell programs. It
executes only the running `api` service's `/app/.venv/bin/hermione-mcp`, with
stdin attached and no TTY. It starts no server, worker, migration, build or
package download. Failed Docker/Compose/container commands preserve their exit
status and diagnostics on stderr. Keep Docker available in the remote
noninteractive shell's PATH and use the same D3 operator Docker context.

### Prepare noninteractive SSH

Use the D3 operator's existing SSH access to the server. This requires command
execution and Docker access, which are operator privileges; it is not a sandbox
for untrusted clients. No system SSH daemon setup is performed by the launcher.
A dedicated local alias avoids a forwarding-only profile:

```sshconfig
Host hermione-server
    HostName your-private-server
    User your-operator
    IdentityFile ~/.ssh/id_ed25519
    IdentitiesOnly yes
    BatchMode yes
    StrictHostKeyChecking yes
    RequestTTY no
```

Provision the correct server host key into the client's `known_hosts`, comparing
its fingerprint through a trusted operator channel before accepting it. Do not
bypass checks with `StrictHostKeyChecking=no` or blindly trust a scan result.
Prepare a key or local agent usable by the desktop's GUI process. An agent/key
that works only in a terminal session may be unavailable to a desktop launched
at login. The launcher never forwards the agent to the server or accepts a
password/passphrase through MCP.

Check noninteractive authentication from the intended client context before
adding the desktop config:

```sh
/usr/bin/ssh -T -o BatchMode=yes -o StrictHostKeyChecking=yes \
  -o ClearAllForwardings=yes hermione-server true
```

Unknown/changed keys or unavailable credentials must fail immediately with an
SSH diagnostic. Resolve them outside the AI conversation. Use the equivalent
absolute SSH executable path if certifying a platform other than macOS.

### Claude Desktop

Add this to
`~/Library/Application Support/Claude/claude_desktop_config.json` on the Mac,
replacing the alias and fixed remote launcher path with the installed values:

```json
{
  "mcpServers": {
    "hermione": {
      "command": "/usr/bin/ssh",
      "args": [
        "-T", "-a", "-x",
        "-o", "BatchMode=yes",
        "-o", "StrictHostKeyChecking=yes",
        "-o", "ClearAllForwardings=yes",
        "-o", "ConnectTimeout=10",
        "-o", "ServerAliveInterval=15",
        "-o", "ServerAliveCountMax=3",
        "hermione-server", "/opt/hermione/mcp-stdio.sh"
      ]
    }
  }
}
```

Fully restart the desktop after editing. This is a **local subprocess** entry.
[Claude's remote connectors](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp)
connect from Anthropic's cloud, including when configured in Desktop, and cannot
reach a private server through the Mac's loopback tunnel. Do not publish the
server to make a cloud connector reach it.

### Cursor Desktop

Use this in the Mac's `~/.cursor/mcp.json` (or a private project MCP config):

```json
{
  "mcpServers": {
    "hermione": {
      "type": "stdio",
      "command": "/usr/bin/ssh",
      "args": [
        "-T", "-a", "-x",
        "-o", "BatchMode=yes",
        "-o", "StrictHostKeyChecking=yes",
        "-o", "ClearAllForwardings=yes",
        "-o", "ConnectTimeout=10",
        "-o", "ServerAliveInterval=15",
        "-o", "ServerAliveCountMax=3",
        "hermione-server", "/opt/hermione/mcp-stdio.sh"
      ]
    }
  }
}
```

[Cursor documents local stdio and Streamable HTTP](https://cursor.com/docs/mcp).
This first path uses stdio for both named desktops. Hermione currently mounts
no HTTP MCP endpoint; a Cursor URL entry is not supported by this launcher.
Do not infer cloud-agent/private-network behavior from desktop support.

### Stream purity, paths and recovery

Keep the remote command a fixed, operator-owned absolute path. SSH remote
commands pass through the remote user's shell; do not interpolate tool inputs,
URLs, model text or arbitrary commands into it. The examples deliberately use
paths without spaces/metacharacters. Paths containing spaces require remote
shell quoting when configuring the fixed command. Do not add `-n`, `-f`, `-N`,
a PTY, detached Compose exec, `sudo` prompts or shell banners. Both SSH and
container exec must retain stdin. `ClearAllForwardings=yes` prevents duplicate
HTTP/web forward bindings in this MCP command channel; D3's ordinary UI/API
forwards stay separate.

Stdout must contain only MCP JSON. Shell startup/SSH rc hooks, Docker and
application diagnostics belong on stderr, which the desktop can log. Do not
merge stderr into stdout or hide all stderr to mask a configuration failure.
An `exec` process inherits container-created environment/cache mounts, not
later shell exports made by PID 1. Keep configuration in D3's bundle/container
configuration; server DB/provider secrets never enter desktop config.

All 18 tools execute on the server. URL DNS/fetching and model access originate
inside the backend container, so a Mac-only or client `localhost` URL is not
reachable through this stdio channel. Existing MCP tools accept **no file
paths**. Do not pass a Mac PDF path to the server; upload local file bytes using
the existing web/HTTP CLI client through D3's tunnel. Paths appearing in source
metadata are evidence strings, not files the Mac can open. A future path tool
would need explicit server-versus-client semantics.

Capture and answers wait for the existing service to finish. Notes can also
invoke enrichment. There is one final result, no token stream, durable job ID
or guaranteed progress notification. SSH connect timeout is 10 seconds;
keepalive interval/count 15/3 detects a broken link, not a hung model call.
Desktop tool deadlines remain client-specific and have not been certified.
Explicit cancellation can stop awaited work; it cannot undo a committed change
or reliably stop synchronous parsing/provider-side computation.

Closing the desktop connection loses that protocol session; restarting the API
container terminates its MCP processes. Reconnect launches a new process; it does not resume a durable task.
Local Compose tests passed clean EOF and abrupt attachment-kill cleanup, but
real SSH loss, host shutdown, GUI launch and desktop behavior remain unverified.
There is no automatic retry or server startup. After a lost mutation response,
inspect the server's state before repeating capture/deletion/curation: the
operation may have committed. Reuse the exact IDs and original optional merge
idempotency key for a deliberate merge replay. Request IDs do not deduplicate
ingestion; cancellation/disconnect does not promise rollback.

## Local development

From a configured backend checkout, `task mcp` or `uv run hermione-mcp` starts
the existing stdio server. The entry point remains `hermione.mcp.server:main`.
This developer path has the full backend/database dependencies; the remote Mac
connection above does not. Neither command runs a daemon listening on a port.

## Tools

### `ingest_url`

Fetches and ingests a URL into the knowledge base.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `url` | string | yes | The URL to fetch and ingest |

Returns a confirmation string with the assigned document ID, or an error message if ingestion failed.

---

### `ingest_note`

Ingests a short text note directly into the knowledge base.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `text` | string | yes | The note content |
| `title` | string | no | Optional title for the note |

Returns a confirmation string with the assigned document ID, or an error message if ingestion failed.

---

### `list_documents`

Lists documents in the knowledge base with their IDs, titles, and processing status.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `limit` | integer | no | Max documents to return (default: 50) |
| `status` | string | no | Filter by status: `pending`, `processing`, `ready`, `failed` |

Returns a list of lines in the format `id — title (status)`.

---

### `search`

Searches the knowledge base using hybrid retrieval. Returns one result per matching document, including its summary and the best-matching chunk.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `query` | string | yes | Search query |
| `limit` | integer | no | Max results to return (default: 5) |
| `source_type` | string | no | Filter by source type (e.g. `url`, `note`) |

Returns a formatted list of results. Each result includes the document title, relevance score, source metadata, summary, and best-matching chunk.

---

### `retrieve_chunks`

Retrieves raw text chunks for use as RAG context. Unlike `search`, this returns individual chunks rather than one result per document.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `query` | string | yes | Search query |
| `limit` | integer | no | Max chunks to return (default: 20) |
| `source_type` | string | no | Filter by source type |

Returns a list of chunks, each prefixed with its source document title and relevance score.

---

### `answer`

Asks a question and returns an answer grounded in the knowledge base. Internally retrieves relevant chunks and passes them as context to a language model.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `question` | string | yes | The question to answer |
| `source_type` | string | no | Filter context to a specific source type |

Returns the generated answer followed by a list of source document titles.

---

### `search_entities`

Searches for named entities extracted from ingested documents.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `query` | string | no | Name or keyword to search for |
| `entity_type` | string | no | Filter by type: `person`, `organization`, `project`, `product`, `location`, `event` |
| `limit` | integer | no | Max entities to return (default: 20) |

Returns a list of matching entities with their type, ID, document count, and optional description.

---

### `entity_documents`

Returns all documents that mention a given entity.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `entity_id` | integer | yes | Entity ID (from `search_entities`) |

Returns a list of document titles and IDs with mention counts.

When passed a retained old entity ID, the response reports the canonical ID
that was resolved before listing documents.

---

### `merge_entities`

Merges one exact source entity ID into one exact canonical target entity ID.
This changes evidence placement and is refused unless `confirm` is explicitly
`true`. Names are not accepted in place of IDs.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `source_id` | integer | yes | Exact positive source entity ID |
| `target_id` | integer | yes | Exact positive canonical target entity ID |
| `confirm` | boolean | no | Must be `true` to perform the merge (default: `false`) |
| `idempotency_key` | string or null | no | Optional key for safely retrying this exact merge request |

Returns both source and canonical IDs. Repeating the same merge is idempotent;
an incompatible replay returns the stable curation error.

---

### `add_entity_alias`

Adds an exact alternate spelling to a canonical entity. It is a mutation and
refuses unless `confirm` is explicitly `true`; it never rewrites historic
document mentions.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `entity_id` | integer | yes | Exact positive canonical entity ID |
| `name` | string | yes | Alternate spelling to add |
| `confirm` | boolean | no | Must be `true` to add the alias (default: `false`) |

---

### `remove_entity_alias`

Removes one manual alias by exact IDs. It is refused unless `confirm` is
explicitly `true`. A merged-source spelling is retained provenance, not a
removable alias.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `entity_id` | integer | yes | Exact positive canonical entity ID |
| `alias_id` | integer | yes | Exact positive alias ID |
| `confirm` | boolean | no | Must be `true` to remove the alias (default: `false`) |

---

### `entity_aliases`

Lists aliases for an exact entity ID. A retained old ID resolves to its
canonical entity and the response reports both IDs.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `entity_id` | integer | yes | Exact positive entity ID |

---

### `document_entities`

Returns all entities extracted from a given document.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `document_id` | string | yes | Document UUID |

Returns a list of entities with their type, ID, and description.

---

### `document_links`

Returns typed relationships between a document and other documents in the knowledge base.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `document_id` | string | yes | Document UUID |

Returns a list of links. Each link includes the relationship type, direction (`outgoing` or `incoming`), the related document title, a confidence score, and an evidence string if available.

### `add_feed`

Subscribes to RSS using `url: string` and optional `title: string = ""`.
The server checks that the URL resolves publicly before fetching. Returns a
sanitized title and stream ID, a duplicate-subscription message or an error.
There is no confirmation flag or general request idempotency key.

---

### `list_feeds`

Takes no parameters and returns stream IDs, sanitized titles, enabled/disabled
state and consecutive-failure counts. As currently implemented this lists
**all stream kinds**, despite the name; the transport preserves that behavior.

---

### `list_mailboxes`

Takes no parameters and lists email stream IDs, usernames, hosts, watched
mailboxes and status. Passwords and encrypted secret IDs are never returned.

---

### `remove_feed`

Takes `stream_id: string` (UUID) and deletes that subscription while retaining
and unlinking existing documents. As currently implemented it accepts **any
stream kind**, despite the name. There is no confirmation flag; invalid/missing
IDs return a text message, and a second deletion reports missing rather than
replaying the original result.

## Resources and prompts

No resources, resource templates or prompts are exposed. All corpus access is
through tools. Successful SDK calls return text content plus
`structuredContent={"result": "..."}`; confirmation refusals and caught domain
errors retain that envelope. The SSH launcher does not translate results or
change tool schemas. See [the exact contract](../architecture/remote-mcp.md#exact-existing-surface-to-retain)
for defaults, formats and error behavior across all 18 tools.

## Developer transport checks

With an existing Python environment containing the locked backend SDK, run the
isolated suite from the repository root (no pytest/global DB fixtures):

```sh
python -m unittest discover -s scripts/mcp_remote_tests -v
```

The suite uses the actual server/SDK, service doubles only for central transport
cases, and network guards. It checks all 18 discovery schemas, confirmation,
result/error envelopes, cancellation, EOF and fixed launcher argv. Existing
business contracts remain covered by `tests/test_entity_curation_mcp.py`,
`tests/test_feed_mcp.py` and the entity-search regression in `tests/test_api.py`;
those DB-backed tests are not replaced by transport mirrors.

An optional local container probe requires an **already-built** backend image;
it does not build, pull or install anything:

```sh
python scripts/mcp_remote_tests/probe_docker.py --image YOUR_LOCAL_BACKEND_IMAGE
```

It creates one unique, labeled container with no network or published ports,
uses the real launcher and Compose exec, checks idle/active EOF and abrupt
local attachment kill, then verifies/removes only its own container. It uses
no DB/provider. It does not enable SSH, launch desktop apps, certify a separate
host, or establish real parsing/provider behavior on disconnect. Exact current
results and remaining release gates are in the architecture document.

For native authenticated SSH lifecycle verification on macOS, using only an
already-local image and standard-library Python 3.11+:

```sh
python3 scripts/mcp_remote_tests/probe_ssh.py --image YOUR_LOCAL_BACKEND_IMAGE
```

This opt-in probe starts `/usr/sbin/sshd` as the current unprivileged user on a
dynamic **127.0.0.1-only** port. It generates temporary host/client keys,
authorized_keys and strict known_hosts; it never changes Remote Login, system
SSH settings, user SSH files, agents or desktop configuration. It fails rather
than requiring privileged setup. Docker/Compose must already be available.

The actual launcher is copied beside isolated bundle files and runs against a
uniquely labeled, network-disabled container with no published ports. The first
phase uses the image's unchanged MCP executable for all 18 complete discovery
schemas, refusal/error envelopes, concurrent sessions and idle EOF. The second
phase mounts the existing guarded service-double fixture over that disposable
container's MCP console script for capture serialization, cancellation, active
EOF and abrupt local/server SSH kills. Both phases retain the fixed launcher
and real SSH/Compose/SDK chain. Cleanup is restricted to owned processes,
temporary files and the exact labeled container.

The API runs with lifespan disabled solely to check dependency-free liveness;
this is not deployment readiness or DB cleanup acceptance. There are no DB or
provider calls. Local SSH tests do not certify a second physical host, actual
network loss, synchronous parsing or Claude/Cursor UI behavior. See the
[M4 evidence and outstanding checks](../history/server-m4-ssh-2026-11-15.md).

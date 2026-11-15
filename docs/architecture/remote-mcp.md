# Private remote MCP (D5 scope)

Status: first-path preparation and native loopback SSH transport verified;
separate-host, real-work disconnect and desktop acceptance remain open.
Audited 2026-11-14 against `3c2b37f`, the installed/locked `mcp==1.27.1`,
[the deployment plan](../plans/server-deployment.md), and
[the roadmap](../roadmap.md). D0–D2 are integrated. D5 release acceptance follows
D3's loopback API/web and authenticated SSH access path.
The selected M4 Mac passed bounded authenticated native SSH transport checks
against the full frozen arm64 build on 2026-11-15; see
[the exact image, fixture and limits](../history/server-m4-ssh-2026-11-15.md).

## Decision

Support **local stdio launched through authenticated SSH into the existing
backend API container first**. Both Claude Desktop and Cursor Desktop launch
`ssh` as their local MCP subprocess; a fixed server-owned command executes
`/app/.venv/bin/hermione-mcp` in the running container with stdin attached and
no pseudo-terminal. The existing 18 tools, services and serialization remain
unchanged. No local Python, SDK, backend package, database credentials, model
runtime, HTTP bridge package or new network endpoint is needed on the client.

```mermaid
flowchart LR
    D[Claude Desktop or Cursor Desktop] -->|Local stdio| C[SSH subprocess]
    C -->|Authenticated SSH stdio channel| L[Fixed server launcher]
    L -->|Container exec, no TTY| M[Existing hermione-mcp process]
    M --> S[Existing Python services]
    S --> P[Private Postgres and model endpoints]
```

The API/web continue using D3's loopback SSH forwards. MCP uses another command
channel under the same operator SSH identity/trust boundary; it needs no port
forward itself. This is suitable for one operator and one or two desktop clients.
A per-client Python process and lazy DB pool are an acceptable bounded cost
here. There is no concrete capability blocker in the audited tools that makes
an API mount and separately distributed relay necessary for the first path.

The SSH principal already controls the server deployment and Docker. Do not
create a second identity/account model, password prompt inside an AI client,
public endpoint, cloud connector, reverse tunnel, AgentField or new framework.
Docker access is operator-level host access; do not advertise this launcher as
a restricted untrusted-user tool. It follows D3's authenticated operator access
policy, while retaining private API/Postgres/model bindings. A future policy
that permits only forwarding and forbids operator commands would require a
forced fixed launcher or revisiting the HTTP alternative; it is not the current
settled single-operator boundary.

## Client support: established facts and release checks

Checked primary client documentation on the audit date:

| Client/path | Established documentation | D5 consequence |
|---|---|---|
| Claude Desktop local MCP | [Claude's connector documentation](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp) distinguishes locally configured servers in `claude_desktop_config.json` from cloud connectors. [Desktop extension documentation](https://support.claude.com/en/articles/10949351-getting-started-with-local-mcp-servers-on-claude-desktop) also supports local MCP packaging. | Configure `/usr/bin/ssh` as the local command with fixed args; no extension or local backend install is required for this design. |
| Cursor Desktop | [Cursor MCP docs](https://cursor.com/docs/mcp) list local stdio and local/remote Streamable HTTP and show both command and localhost URL configurations. | Use the same SSH stdio command initially; a future direct HTTP path could use the D3-forwarded URL. Do not extend this claim to Cursor cloud agents or remote execution environments. |
| Claude Desktop remote connector | The same Claude documentation says remote connectors originate in Anthropic's cloud and need public HTTPS reachability, even when configured in Desktop. | This cannot reach a private loopback SSH forward. Do not publish Hermione to make it work. Direct private HTTP in Desktop's local configuration is not established by these docs. |

No desktop application was launched in this audit. These are documented
capabilities, not an end-to-end client certification. Record exact desktop
versions, configuration and observed results in D5 acceptance. There is no
universal client timeout established here; measure both clients. Neither the
current guide's “any MCP-compatible client” wording nor MCP support in general
establishes direct HTTP support for a particular client.

## Exact existing surface to retain

Authority: [server.py](../../src/hermione/mcp/server.py), not the abbreviated
guide, which omits feed/mailbox tools. An in-process SDK enumeration found
**18 tools, zero resources, zero resource templates, and zero prompts**. Preserve
empty lists and initialization capabilities; do not invent resource URIs or
prompts. There is no MCP file ingestion or document-detail tool today.

All tool callables return `str`. SDK 1.27.1 exposes an output schema of
`{"type":"object","properties":{"result":{"type":"string","title":"Result"}},"required":["result"],"title":"<toolName>Output"}`.
A successful call includes both a text content block and
`structuredContent={"result": <same string>}`, with `isError=false`.
Refusals and caught domain errors also use that successful text envelope;
validation errors and unhandled exceptions use the SDK's error handling.
Every transport must retain the entire result, not extract just
`content[0].text`, double-wrap structured content, or translate all domain errors
into JSON-RPC errors. Preserve descriptions and input/output schemas as well.

In the tables, `str`, `int`, and `bool` describe the existing schemas; defaults
are literal. `E` means `Annotated[int, Field(strict=True, gt=0)]`: an exact positive
integer, never a name, Boolean or numeric string. Existing direct-call checks
also reject invalid entity IDs. Other parameters retain current SDK/Pydantic
coercion; D5 does not silently tighten input validation. `{x}` below denotes
interpolated data, and `\n` is an actual newline.

### Capture, listing and retrieval

| Exact signature | Current results and behavior |
|---|---|
| `ingest_url(url: str)` | Waits for acquisition and the service pipeline. `Ingested URL as document {doc_id}` or `Failed to process URL (document {doc_id})`. Acquisition may raise before an ID exists. No confirmation/key. |
| `ingest_note(text: str, title: str = "")` | Passes `title or None`; waits for processing, including enrichment. `Ingested note as document {doc_id}` or `Failed to process note (document {doc_id})`. No confirmation/key. |
| `list_documents(limit: int = 50, status: str = "")` | Empty status means all; otherwise exact enum-name lookup. `Unknown status '{status}'. Valid values: pending, processing, ready, failed.` on invalid status; `No documents found.` when empty. Otherwise `- {document_id} — {title} ({status})` lines, ordered by document UUID, not newest-first. |
| `search(query: str, limit: int = 5, source_type: str = "")` | Empty source type becomes `None`; calls document search without graph expansion. `No results found.` or blocks separated by `\n---\n`: `### Result {i}: {title}\n**Score:** {score:.4f}\n`, optional `**Source:** {k=v, ...}\n`, optional `\n{summary}\n`, then `\n**Best match:** {best_chunk}\n`. Metadata follows dictionary iteration order. |
| `retrieve_chunks(query: str, limit: int = 20, source_type: str = "")` | Empty source type becomes `None`. `No results found.` or `[{title}] (score: {score:.4f})\n{content}` blocks separated by `\n\n---\n\n`. Returns individual ranked chunks, not document deduplication or summary text. |
| `answer(question: str, source_type: str = "")` | Empty source type becomes `None`; service retrieval limit remains 10. Returns `result.text`, optionally followed by `\n\n**Sources:** {titles joined with ', '}`. Titles are deduplicated through a set, so source order is not stable across processes. No token stream, job ID or rich citation object is returned. |

### Graph and explicit curation

| Exact signature | Current results and behavior |
|---|---|
| `search_entities(query: str = "", entity_type: str = "", limit: int = 20)` | Clamp limit to at least zero, request that per type, flatten groups and truncate to one total limit. `No entities found.` or `- **{name}** ({entity_type}, id={entity_id}, docs={document_count})`, optionally `: {description}`. |
| `entity_documents(entity_id: E)` | Missing: `Entity lookup failed [entity_not_found]: entity {entity_id} not found`. Retained old ID adds `Requested entity {requested} resolved to canonical entity {canonical} ({name}).\n`. Then `No documents found for canonical entity {canonical}.` or `Documents mentioning canonical entity {canonical}:\n` plus `- **{title}** (id={document_id}, mentions={mention_count})` lines. |
| `merge_entities(source_id: E, target_id: E, confirm: bool = False, idempotency_key: str \| None = None)` | Without confirmation: `Refusing entity merge: rerun with confirm=true after reviewing the exact IDs.` Otherwise calls the service with the unchanged optional key. Success: `Merged source entity {source} into canonical entity {canonical} ({name}); affected documents={count}.` Replay: `source entity {source} already resolves to canonical entity {canonical} ({name}); idempotent replay.` |
| `add_entity_alias(entity_id: E, name: str, confirm: bool = False)` | Without confirmation: `Refusing alias addition: rerun with confirm=true after reviewing the exact ID.` Success: `Alias {name!r} (id={alias_id}) is present on canonical entity {canonical}.` |
| `remove_entity_alias(entity_id: E, alias_id: E, confirm: bool = False)` | Without confirmation: `Refusing alias removal: rerun with confirm=true after reviewing the exact IDs.` Success: `Removed alias {name!r} (id={alias_id}) from canonical entity {canonical}.` |
| `entity_aliases(entity_id: E)` | Missing: `Entity curation failed [entity_not_found]: entity {entity_id} not found`. Old ID prefix: `Requested entity {requested} resolved from entity {resolved_from} to canonical entity {canonical} ({name}).\n`. Then `No aliases for canonical entity {canonical} ({name}).` or `Aliases for canonical entity {canonical} ({name}):\n` and `- {name!r} ({kind}{optional_id})` lines. Kind is `merged source` or `manual alias`; optional ID is `, id={alias_id}`. |
| `document_entities(document_id: str)` | UUID parsing; invalid: `Invalid document ID: {document_id}`. Empty: `No entities found for document {document_id}.` Otherwise `Entities in document {document_id}:\n` and `- **{name}** ({entity_type}, id={entity_id})` lines, optionally `: {description}`. |
| `document_links(document_id: str)` | UUID parsing; invalid: `Invalid document ID: {document_id}`. Empty: `No links found for document {document_id}.` Otherwise `Links for document {document_id}:\n` and `- [{direction}] **{link_type}** → {other_title}` lines, optionally ` (score={score:.3f})`, optionally ` — {evidence}`. |

Curation mutations catch `EntityCurationError` and return exactly
`Entity curation failed [{code}]: {exception message}`. The exact-ID direct-call
error is `{parameter} must be an exact positive integer entity ID; names are not
accepted.` Confirmation is checked before service invocation. Preserve this
guard even if the client has its own tool-approval dialog. Merge is idempotent
for the same source/target; the optional key binds a replay to that operation
and conflicts retain the service's stable code. Alias addition is idempotent
for the same normalized spelling/owner; removal replay may report
`alias_not_found`. Merged-source spellings retain provenance and cannot be
removed as manual aliases. There is no general mutation idempotency facility.

### Subscriptions

| Exact signature | Current results and behavior |
|---|---|
| `add_feed(url: str, title: str = "")` | Public-address check before fetching; failure: `URL must resolve to a public address.` Uses supplied or fetched title, sanitizes it, creates RSS stream. Duplicate: `Feed already subscribed: {sanitized_url}`. Success: `Subscribed to feed {sanitized_title!r} (id={stream.id}).` No confirmation/key. |
| `list_feeds()` | `No feeds subscribed.` or `- {id} — {sanitized_title_or_url} ({enabled_or_disabled}, {consecutive_failures} failures)` lines. **As built it calls `get_streams()` without a kind filter and lists all stream kinds**, despite its name. Preserve this behavior in D5; a correction is a separate explicit change. |
| `list_mailboxes()` | Filters `kind=email`. `No email streams configured.` or `- {id} — {username} on {host} (mailboxes: {comma_joined_mailboxes}, {enabled_or_disabled}, {consecutive_failures} failures)` lines. Missing host falls back to stream URL; other missing fields are empty. No passwords/secret IDs are returned. |
| `remove_feed(stream_id: str)` | Invalid UUID: `Invalid stream ID: {stream_id}`. Missing: `No feed found with ID {stream_id}.` Success: `Removed feed {stream_id}. Existing documents are retained but unlinked.` **As built it accepts any existing stream kind**, because lookup has no kind filter. No confirmation/key. Repeating deletion returns missing. |

Feed output sanitization strips Markdown links, URL schemes and Markdown
metacharacters through `_safe_title`; preserve it, including current fallback
behavior. Stream uniqueness prevents duplicate `(kind,url)` subscriptions, but
does not provide a universal retry key. Read operations do not mutate corpus
state, though search/answer may invoke model endpoints. Note and URL capture
have no request idempotency key; a lost response must not trigger an automatic
second ingestion. Do not equate the mutable-stream content hash with capture
request deduplication.

## Machine boundaries and slow calls

None of the 18 MCP signatures accepts a filesystem path. URL fetching, DNS,
provider access, feed checks, secret decryption and processing execute on the
**server inside its backend container**. A Mac-only or laptop `localhost` URL
does not become reachable by the server through the MCP SSH channel. Do not
interpret `file://`, MCP roots or path-looking strings as uploads. Paths
embedded in metadata are evidence strings, not readable client files. Any future
path-based tool would refer to the server/container filesystem unless it
explicitly transferred bytes; never silently reinterpret a Mac path there.
The desktop's executable and SSH config/identity paths remain client-local.

For a client-local PDF, use the existing independent web/CLI byte upload to
`POST /api/ingest/file` through D3's HTTP tunnel. There is no existing MCP
`ingest_file` or document-detail tool to preserve or claim. Adding file capture
would be an additive capability with its own byte/size contract, outside D5.

Existing ingest tools await the complete service pipeline. Notes also embed,
summarize and extract entities; they are not fast DB-only writes. `answer`
awaits a complete generation. All return a single final result, with the client's
pending-call indicator while waiting. There are no current MCP progress events,
streamed answer tokens or durable job IDs. Do not route these tools through
unrelated durable chat/intelligence-turn APIs or claim their replay semantics.
`list_documents` and the D3 UI can inspect known document IDs; a lost answer has
no durable result handle. Adding HTTP SSE alone would not change that behavior.

Set SSH connection timeout to 10 seconds and encrypted keepalive interval/count
to 15 seconds/3. These detect connection loss, not a hung tool or a total tool
deadline: a healthy server can reply to SSH keepalives during long model work.
Existing URL acquisition uses a 30-second HTTP timeout; generation calls use
120 seconds and no provider retries; embedding sets no explicit application
timeout. Sequential stages may exceed one provider timeout. Keep these service
policies unchanged in this transport slice. Measure bounded capture/answer
fixtures with both desktops and record their actual timeout behavior.

If a named desktop times out on the acceptance fixture, D5 is not accepted for
that client. Address the observed limitation explicitly (for example separately
scoped additive async capture/status tools), rather than returning pending under
current synchronous success text or inventing a new approval gate. Long-running
observability for this first path consists of pending UI, server stderr/logs and
document state where known; it does not promise reload-safe execution.

## Concrete SSH launcher contract

A representative client entry for macOS (the remote alias/command are examples
of the proposed installation contract, not already installed artifacts):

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

For Cursor, add its documented `type: "stdio"` field alongside this entry.
The dedicated SSH alias resolves the D3 operator host/user/key and must permit
command execution; do not reuse a forwarding-only `SessionType none`/`-N`
profile. `ClearAllForwardings=yes` avoids opening duplicate D3 local ports when
the client creates an MCP process. Do not add `-n`, `-f`, `-N`, a PTY, detach,
agent forwarding or an interactive `sudo` prompt: MCP needs stdin and the
foreground command's lifetime. A local SSH executable/config is the entire
client dependency footprint. Use the equivalent absolute SSH path on other
advertised platforms and test it before claiming support.

Before enabling the desktop config, verify the server host-key fingerprint by
the operator's trusted setup channel and populate known_hosts. Use an available
key/agent that works noninteractively for the GUI process. Unknown/changed host
keys, locked/unavailable keys and denied access must fail on stderr with nonzero
exit, not ask questions on the protocol stream or bypass host-key validation.
No password/key contents enter MCP args, logs or the remote command. Validate
from the same GUI launch context: a key loaded only in a terminal shell may
not be available to the desktop.

The implemented [launcher](../../scripts/mcp-stdio.sh) is installed beside
`release.env`, `operator.env` and `compose.yaml`, not in a separate `bin`
directory or through a symlink from elsewhere. The operator owns the script
and directory. It rejects all arguments and fails before Docker if any adjacent
file is missing/unreadable. It reads exactly one unquoted literal
`HERMIONE_PROJECT=<name>` from `release.env` without sourcing either env file;
the name must match `[a-z0-9][a-z0-9_-]*`. Duplicate/missing/quoted/expanded or
invalid values fail on stderr. The final command is:

```sh
exec docker compose \
  --project-directory "$bundle_dir" \
  --env-file "$bundle_dir/release.env" \
  --env-file "$bundle_dir/operator.env" \
  --file "$bundle_dir/compose.yaml" \
  --project-name "$project" \
  exec -T --interactive api /app/.venv/bin/hermione-mcp
```

`--project-name` explicitly overrides ambient `COMPOSE_PROJECT_NAME` and the
Compose top-level name. Absolute file paths and the explicit project directory
avoid accidental cwd/`COMPOSE_FILE` selection. The Docker executable/context
still come from the trusted operator's noninteractive environment. D3 packaging
must place the reviewed executable beside its actual generated files; no source
checkout, fixed container-ID guess or extra local client package is needed.
Do not let tool inputs, document text, URLs or an arbitrary remote shell snippet
select commands, services or paths. SSH sends the fixed remote command through
the user's shell; an argument array alone does not escape that shell. The
example absolute path has no shell metacharacters/spaces. If an install path
contains spaces, quote it for the remote shell when configuring the fixed
command, never by incorporating MCP input.

Compose exec keeps stdin attached and separates stderr without a TTY. Run the
image-installed MCP executable directly, without `uv run`, installs/builds,
API startup, migrations, worker startup or `compose run`. The API container
must already be running from D3's validated/migrated install. Exec inherits
container-created configuration, networks and key/cache mounts, not later
PID 1 shell exports. If D3 changes provisioning to process-only exports, the
launcher will need the equivalent server-side configuration loader. Backend
DB/provider secrets never enter the Mac configuration.

Stdout is exclusively newline-delimited MCP JSON. Keep shell startup scripts,
SSH rc hooks, launcher, Compose diagnostics, configuration checks and library
progress banners off stdout; send diagnostics to stderr without merging it.
Current Python `setup_logging()` uses stderr. Verify capture paths too: a clean
handshake alone does not prove every parser/library keeps stdout clean.
Do not suppress all stderr just to hide a broken installation.

## Process lifecycle, cancellation and retry

Each desktop connection creates a foreground SSH/Compose exec/Python chain.
This adds a Python process, its imports and a lazy SQLAlchemy engine/pool per
client; there is no persistent MCP HTTP session manager. Current tools call
services directly and **none enqueue Procrastinate jobs**, so `mcp.main()` does
not need to open the API's queue pool. Feed creation persists a subscription;
the independent worker discovers/polls it. Do not start a worker per desktop
or accidentally import the API entrypoint to run stdio. Two active desktops
can load duplicate parsing/model-client memory and make concurrent requests;
acceptance measures this bounded cost and DB connection use for two clients.

- Closing stdin makes the SDK's stdio server return; native subprocess tests
  passed idle EOF and EOF while an awaited service double ran. The actual local
  launcher/Compose exec probe also passed both cases with no MCP PID remaining.
  Native loopback SSH now also passes idle/active EOF and both local-client
  and owned server-SSH process kills on the selected M4 Mac, with no MCP PID
  remaining. Active calls use a guarded service double, not real processing.
  OS process exit releases sockets, but real DB pool use was not exercised.
  Verify separate-host SSH and connection release during actual work before
  claiming full release acceptance; do not add an unused queue lifecycle.
- Forward MCP `notifications/cancelled` unchanged via stdio. The SDK can cancel
  awaited work by request ID; a probe verified a slow service double stops and
  the same session still pings. Cancellation cannot undo committed mutations,
  reliably abort provider-side computation or kill synchronous/thread parsing.
  The SDK owns its cancellation wire outcome; do not invent replacement text.
- Killing local SSH or losing the network does not guarantee immediate remote
  process death or rollback. Local Compose attachment SIGKILL left no MCP
  process in the bounded probe; this does not establish every SSH signal or
  network-loss path. Keepalive bounds detect a dead link,
  not a blocked remote Python function. If release tests leave orphan processes,
  add a small server-side supervisor/EOF cleanup tied to the exec session in
  this launcher slice and test bounded termination. Do not advertise clean
  disconnect recovery until that test passes. This is an acceptance obligation,
  not evidence of a current blocker or a requirement for an HTTP framework.
- API container stop/restart terminates exec processes; Docker does not restart
  them. The desktop reconnect action launches a new SSH stdio process. Preserve
  exit codes and stderr for stopped/missing containers, deployment failure or
  transport loss; no retry loop, auto-start server, migration or polling daemon.
- Do not automatically repeat any tool on reconnect. Capture has no request
  idempotency key; a lost response can follow a successful commit. Inspect state
  before retrying. Merge replay uses the same exact IDs/key; alias/feed duplicate
  semantics remain as documented above. JSON-RPC request IDs are not durable
  service keys. Read retries are safe for corpus state but can repeat model work.

The [cancellation](https://modelcontextprotocol.io/specification/2025-11-25/basic/utilities/cancellation)
and [progress](https://modelcontextprotocol.io/specification/2025-11-25/basic/utilities/progress)
specifications define optional protocol messages, not guarantees that a desktop
renders progress or a service mutation can roll back. No new durable task
protocol is needed for this first path.

## HTTP alternatives and coverage gaps

| Option | Advantages | Cost/limitation |
|---|---|---|
| SSH stdio into existing backend container (**selected**) | Same tool code and SDK; both named local desktop clients; SSH/config only on Mac; no HTTP endpoint or separate client artifact. | Operator command/Docker access; one process/lazy DB pool per desktop; coupled to running API container; remote exec EOF/disconnect and stdout purity need release verification. Appropriate for the current one-operator scale. |
| Thin local stdio adapter calling `/api` REST | Uses the independent-client API pattern and D3 forwarded API; no MCP HTTP listener. | Must package a lightweight client, duplicate 18 schemas/text/error contracts, fill missing HTTP contracts and reconcile queued versus synchronous ingestion. |
| Mount existing FastMCP on private Streamable HTTP | Tool functions remain the authority; Cursor can connect directly; shares the API process rather than per-client backend processes. | Needs parent lifespan/session handling and Host/Origin protection; does not by itself cover Claude Desktop's private path. A separate local stdio transport relay is needed for that named client. |

If later selected, mount a fresh FastMCP instance per API app at `/mcp`, after
existing API routes. Build `streamable_http_app()` before entering
`mcp.session_manager.run()` in the **parent** lifespan alongside Procrastinate;
mounted sub-app lifespans do not run automatically and managers are single-use.
Retain existing stdio development use and identical tool callables. Start with
one ASGI worker, `stateless_http=False`, `json_response=False`, no event store,
legacy SSE endpoints or experimental tasks. Sessions then live only in process
memory; SDK 1.27.1's idle-session timeout is unset. Session IDs are not credentials.
Preserve D3 loopback bindings and Host/Origin validation; do not add public
exposure or OAuth/account infrastructure. Native desktop access needs no wider
browser CORS policy. Any intermediary must pass SSE unbuffered.

For Claude Desktop with that future HTTP server, a separately packaged relay
could connect public `stdio_server()` and `streamable_http_client(url,
http_client=client, terminate_on_close=True)` streams with concurrent pumps.
Forward the desktop's initialization, IDs, metadata, notifications and full
results; do not create a second `ClientSession` or re-register tools locally.
The raw HTTP primitive was probed successfully. Use the preferred underscored
`streamable_http_client`; the old spelling exists but is deprecated. Pin the
verified SDK version; its Python requirement is >=3.10 and its dependency set
includes HTTPX/AnyIO/Pydantic/Starlette/Uvicorn, but no Hermione/Docling/torch or
DB driver. This is lighter than the backend, yet more client installation than
SSH. Avoid a runtime package download in desktop configuration.

For such a relay, explicit HTTP connect/pool 10s, write 30s and read-idle 600s
would be a starting transport policy, not a total tool deadline. Forward explicit
cancellation concurrently; close a session on normal exit, exit nonzero on
transport/session failure, and reconnect fresh without replaying calls. There
is no durable replay without an event store: an HTTP disconnect is not
cancellation, as distinguished by the
[MCP transport specification](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports).
Do not claim direct Cursor timeout behavior follows relay settings. This is a
future alternative specification, not implementation required for SSH-first D5.

REST coverage audit, useful if a later decision selects that adapter:

| MCP tools | Existing HTTP coverage and exact gaps |
|---|---|
| `ingest_url` | `POST /api/ingest/url` returns 202 `{id,status:"pending"}` after enqueue, unlike synchronous MCP. Polling `GET /api/documents/{id}` could wait for ready/failed, but introduces worker dependency and different acquisition/error timing. Exact parity needs a synchronous service adapter or an explicitly revised contract; reporting pending as success is wrong. |
| `ingest_note` | `POST /api/ingest/note` invokes the same synchronous service and returns `{id,status}`. Bridge must map empty title to null, format text identically and preserve failed results. |
| `list_documents` | `/api/library` supports status but orders by created/updated/source with cursors, not UUID. There is no equivalent UUID-ordered list endpoint. Add a thin `docs.service.list_documents` route/schema, rather than approximate with the first library page. |
| `search`, `answer` | `/api/search` and `/api/answer` cover service data. Adapter must send MCP's different search default 5 and answer service limit 10, normalize empty source type, reconstruct exact text/metadata, and preserve unordered source-title semantics. HTTP answer citations contain richer data, not the current MCP result. |
| `retrieve_chunks` | No HTTP route for `query.service.search_chunks`. Document search's best chunk is not a substitute. Add request/response schemas and a thin chunk-retrieval route, preserving rank/content/score. |
| `search_entities` | `GET /api/entities?query=...&type=...&limit=...` supplies groups with one total limit. Clamp negative MCP limits before calling HTTP, flatten in existing group order and preserve formatting. |
| `entity_documents`, `entity_aliases` | `GET /api/entities/{id}` includes canonical resolution, documents and aliases. Adapter must preserve requested versus canonical IDs, empty text and differing not-found messages. |
| `merge_entities`, `add_entity_alias`, `remove_entity_alias` | HTTP merge/alias routes exist; merge key goes in `Idempotency-Key`. HTTP routes do not have MCP's confirmation flag: refuse locally before sending any request. Translate stable HTTP domain codes/messages back to current text, not generic status errors. Preserve strict entity ID validation. |
| `document_entities`, `document_links` | `/api/documents/{id}/entities` and `/links` supply the data. Preserve UUID validation, empty results, formatting and domain-error distinctions. |
| `add_feed` | `POST /api/streams` can create RSS, but lacks MCP's upfront public-address assertion; title resolution/fallback and sanitization differ and duplicate is HTTP 409 `stream_exists`. A bridge must put public-address enforcement/fetch policy on the server (client DNS is the wrong machine), and preserve title/error behavior. Generic stream CRUD alone is not parity. |
| `list_feeds`, `list_mailboxes`, `remove_feed` | `GET /api/streams` and `DELETE /api/streams/{id}` cover data/deletion. Keep the actual all-kind behavior of feed tools, filter email for mailboxes, redact secrets, retain sanitization and map missing/invalid cases to exact tool text. |

REST bridge minimum extra scope would therefore include chunk retrieval,
UUID-ordered document listing, a synchronous URL-ingest/parity strategy,
server-side feed-validation parity, shared formatting/error contracts and
adapter conformance tests. The chosen SSH stdio path needs none of those HTTP
business routes. Do not add a generic “execute arbitrary service function” API.

## Implemented preparation and remaining integration

Only these bounded files are involved:

- `scripts/mcp-stdio.sh`: executable fixed launcher with adjacent-file checks,
  inert/validated project selection, explicit Compose project/files, retained
  stdin, no TTY, direct existing MCP entrypoint and exit forwarding.
- `scripts/mcp_remote_tests/test_launcher.py`: temporary bundles and fake Docker
  verify exact argv/project pinning despite conflicting ambient Compose values,
  a bundle path with spaces, arguments/missing files, no shell sourcing and
  failure/stdout/stderr propagation.
- `scripts/mcp_remote_tests/test_stdio.py` and `stdio_fixture.py`: isolated
  standard-library unittest discovery outside global pytest DB fixtures; the
  existing server/SDK supplies all 18 schemas. Central refusal/success/error,
  strict entity validation, cancellation and idle/active EOF use bounded
  subprocesses with forbidden real-service imports and network audit guards.
  Service doubles do not mirror the 18 business implementations.
- `scripts/mcp_remote_tests/probe_docker.py`: explicit opt-in probe requiring an
  already-local image. Creates one uniquely labeled network-disabled container,
  checks actual launcher/Compose exec discovery/refusal/EOF plus active EOF and
  abrupt local attachment loss, checks for remaining MCP PIDs, then removes
  only its own verified container. No build, pull, DB, provider or public port.
- `scripts/mcp_remote_tests/probe_ssh.py`: opt-in macOS unprivileged loopback
  SSH fixture with temporary keys/strict trust, actual copied launcher,
  complete discovery parity and two-session isolation. Against an already-local
  image, guarded service doubles establish cancellation, active EOF and local/
  server SSH kill cleanup while dependency-free API liveness survives. No
  system/user SSH changes, inference, DB, downloads or exposed listener.
- `docs/guides/mcp.md` and this document: operator SSH examples, all 18 tools,
  fixed command/config/path/retry contract and actual evidence/limits.

No application, API, CLI, dependency, config, root Compose or deployment bundle
file changed. No demonstrated lifecycle defect required a server change.
D3 subsequently packaged `mcp-stdio.sh` executable beside the three bundle files
in `9021c94`, verifying identical bytes, mode 0755 and payload checksums.
Packaging was separate from this launcher slice. Native loopback SSH has since
passed on the selected M4 Mac; separate-host and desktop certification remain
gates below. The HTTP alternatives are future scope, not bundled into
this first path.

## Test acceptance for implementation

- Discover all 18 names/descriptions/input/output schemas over a real stdio
  subprocess and SSH-launched process; compare structurally with current
  FastMCP discovery. Preserve empty resource/template/prompt listings and
  initialization metadata. Test string and integer request IDs and full text
  plus structured results, including SDK errors rather than rewrapped text.
- Preserve all existing business tests rather than duplicating 18 tool bodies
  in new transport fixtures. The new suite compares every full discovery schema
  with actual registrations and exercises central refusal/success/error paths,
  default title conversion and strict ID validation over the wire. Original
  curation/feed tests and the API entity-search limit regression remain evidence
  for replay, canonical resolution, feed sanitization and all-kind behavior.
  Run those against an explicitly disposable DB in release regression checks;
  they were read, not run, in this no-DB preparation slice.
- All three curation tools must refuse before mutation without confirmation;
  merge forwards the exact optional key. Existing service tests must retain
  successful/incompatible merge replay, alias duplicate/removal and feed
  duplicate/missing results. Run relevant API/entity/feed regressions against
  an explicitly disposable DB during implementation; no business change is
  required for transport parity.
- Assert MCP-only stdout for handshake **and capture/query paths**, stderr
  diagnostics, no PTY at either hop, stdin retained and fixed Docker argv.
  Test missing Docker/container, stopped API, denied Docker access and nonzero
  remote exit. Host/user/command inputs come only from operator configuration;
  no tool arguments may become shell commands or extra launcher arguments.
- Against real D3 SSH/container deployment: absent/changed known_hosts and
  missing/locked SSH keys fail noninteractively; host-key checks are never
  disabled. Test from GUI startup with the intended key/agent. Verify existing
  HTTP forwards are unaffected and no MCP, DB or model port is published.
- Two desktops connect concurrently and retain independent stdio sessions;
  closing one does not stop API/worker or the other desktop. Measure remote
  process memory and DB connections at idle/after capture, and verify those
  processes/connections disappear on EOF, cancellation plus exit and abrupt
  client/SSH kill. Test API container restart and later desktop reconnect.
- Use a controlled slow awaited tool/provider: pending UI, concurrent ping,
  original-ID cancellation, unaffected later calls and bounded EOF cleanup.
  Include synchronous parsing/late-cancel and after-commit response-loss cases;
  do not assert rollback. Interrupt the network and verify any remote orphan
  handling before claiming bounded cleanup. No automatic tool replay or
  background server restart is permitted.
- On a separate Mac with only SSH/config and the desktop clients (no Python
  backend/SDK, Docling, DB credentials or server secrets), verify Claude Desktop
  and Cursor Desktop discover every tool, capture note/URL, search, retrieve
  raw evidence and answer over a bounded slow fixture. Record wall times,
  client timeout/cancel/reconnect behavior and exact versions. A client-local
  PDF remains an existing HTTP-client byte upload, not new MCP capability.

There is no unavoidable new product decision for this path. Exact D3 install
paths/launcher integration, measured latency, clean disconnect behavior and
client version certification are routine implementation/release acceptance
work, not architectural approval gates. Do not declare D5 shipped from the
local probes alone.

## Initial audit evidence and verification limits

Read the roadmap/deployment plan, MCP guide/server, existing MCP curation/feed
tests and entity-search limit regression, API app/routes/schemas and the ingest,
query, docs, graph and streams service contracts. Existing MCP tests mostly call
registered functions directly through private tool-manager internals; they do
not establish transport/session behavior. Root `tests/conftest.py` recreates a
Postgres test database automatically, so this documentation audit did not run
that suite or contact a database/provider.

Ran ephemeral stdin Python probes with `PYTHONPATH=src` and
`PYTHONDONTWRITEBYTECODE=1`, using the already installed interpreter at
`/Users/sharat/orca/workspaces/hermione/hermione-d0-connection/.venv/bin/python`:

1. `importlib.metadata.version("mcp")` reported `1.27.1`, matching `uv.lock`.
   Inspected signatures, settings, public listings and installed implementation.
   Confirmed FastMCP's transport selection, `streamable_http_app()` and
   `session_manager.run()`; settings include loopback Host/Origin protection,
   stateful HTTP, SSE and no auth/event store by default.
2. Mounted the existing FastMCP in a temporary in-memory FastAPI app and used
   `httpx.ASGITransport`, without sockets. Two initialize requests produced
   distinct sessions; tools/list returned 18; resource/template/prompt lists
   were empty. A merge call without confirmation returned its exact text and
   structured result. Invalid Origin returned 403, invalid Host 421; session
   DELETE succeeded and a later use returned 404. Parent lifespan started and
   stopped the manager successfully.
3. Used the public `streamable_http_client` raw streams against the same
   in-memory transport in a fresh process, without `ClientSession`. Initialize,
   initialized notification, mixed-ID discovery and merge refusal traversed
   correctly, retaining full results. This establishes the raw relay primitive,
   not a finished stdio subprocess, cancellation, live SSE socket, SSH tunnel
   or desktop-client implementation.

4. Started the actual `python -m hermione.mcp.server` stdio subprocess with
   pipes, initialized it, listed all 18 tools, and called merge without
   confirmation. Stdout contained only valid MCP JSON and the full refusal
   envelope; closing stdin exited code 0 within five seconds.
5. In a separate real stdio subprocess, substituted only an ephemeral in-memory
   `hermione.query.service` double whose search awaited a 30-second sleep.
   A `notifications/cancelled` with the original string request ID stopped
   the awaited function within five seconds; a subsequent ping succeeded and
   EOF exited code 0. No application file or real service state was changed.

At initial audit time the SSH/container path was not exercised: no remote host
or released D3 bundle was supplied; the later local container probe is recorded below. Local EOF/cancellation tests establish SDK behavior, not
Docker exec teardown or desktop certification. Inspected the current Dockerfile,
API startup/config validation, DB engine and queue connector as well: the image
contains `/app/.venv/bin/hermione-mcp`; exec inherits container configuration;
all current MCP tools avoid Procrastinate enqueue operations. Checked official
[OpenSSH command behavior](https://man.openbsd.org/ssh.1),
[SSH configuration](https://man.openbsd.org/ssh_config.5) and
[Compose exec behavior](https://docs.docker.com/reference/cli/docker/compose/exec/)
for the proposed launcher. OpenSSH documents shell interpretation of remote
commands; Compose allocates a TTY by default and therefore needs `-T`.

No dependencies installed, no ports bound, no paid calls, publication or
persisted application changes. Official current SDK `main` has already diverged;
use the [versioned FastMCP source](https://github.com/modelcontextprotocol/python-sdk/blob/v1.27.1/src/mcp/server/fastmcp/server.py),
[versioned HTTP transport](https://github.com/modelcontextprotocol/python-sdk/blob/v1.27.1/src/mcp/client/streamable_http.py)
and [versioned stdio transport](https://github.com/modelcontextprotocol/python-sdk/blob/v1.27.1/src/mcp/server/stdio.py)
alongside local probes when implementing. Do not copy newer API names or session
defaults without verifying the release actually being shipped.

## Preparation verification (2026-11-14)

The 11 isolated tests passed using the already-installed Python environment:

```sh
PYTHONDONTWRITEBYTECODE=1 /Users/sharat/orca/workspaces/hermione/hermione-d0-connection/.venv/bin/python \
  -m unittest discover -s scripts/mcp_remote_tests -v
```

Coverage includes all 18 exact discovered schemas/metadata, empty resources/
templates/prompts, both text and structured result content, all three curation
refusals before real service import, invalid integer/Boolean/string IDs,
unknown-tool SDK errors, unchanged note-adapter success/default title, original
request-ID cancellation followed by ping and EOF during active awaited work.
All subprocess stdout was protocol JSON; attempted network access is forbidden
by the test audit hook. Launcher tests cover explicit project precedence,
exact absolute argv, retained stdin, separated stdout/stderr, refused arguments,
missing files, malformed/duplicate/expansion project values and Docker exit 73.
Shell syntax, Ruff lint/format, document JSON/local links and diff checks passed.

The optional actual Docker probe passed with:

```sh
PYTHONDONTWRITEBYTECODE=1 /Users/sharat/orca/workspaces/hermione/hermione-d0-connection/.venv/bin/python \
  scripts/mcp_remote_tests/probe_docker.py --image hermione-d3-bundle-smoke-api:latest
```

Recorded local image ID:
`sha256:d5fb1db289ad5edc20f6ee1d525fa298c87197dff20d39d1d8b923ff87a1be85`
(linux/arm64, SDK 1.27.1); the Docker-compatible server reports version 6.0.2
and was subsequently identified as Podman Engine 6.0.2, with Docker CLI 28.1.1
and Compose 2.35.1. This is not Docker Desktop acceptance.
Fixture `hermione-mcp-probe-7fed254c0899` had network mode `none`, no published
ports and only a readonly test helper bind. Its PID 1 was a sleeping Python
fixture, **not an actual API/worker deployment**. Existing image code and the
real launcher returned 18 tools and the intact merge refusal; idle EOF exited
zero with no extra stdout. Compose exec of that existing server with only a
slow service double exited zero on active EOF. SIGKILL of the local Compose
attachment during the same awaited work left no MCP process according to
`docker top` checks. The uniquely labeled container was ownership-verified and
removed; no Docker network or volume was created or removed.

This establishes local Compose exec attachment/EOF behavior for that image and
runtime, without DB/provider calls. It does not establish actual parser or DB
cleanup, real SSH network loss/host shutdown, two simultaneous desktop resource
use, GUI key-agent behavior, released bundle installation or separate-host
Claude/Cursor operation. No system SSH daemon was enabled, dependencies
installed, paid calls made, ports opened or artifacts published. The first-path
preparation and subsequent bundle inclusion are complete; D5's release outcome
remains open until those real-client checks pass.

## Native M4 loopback SSH verification (2026-11-15)

The [native SSH probe](../../scripts/mcp_remote_tests/probe_ssh.py) passed using
the full frozen linux/arm64 backend built from `a73c0ae0d02fae72dfd40cbb4fbfb1e76b5f4dc8`,
image `sha256:86f84046bab5e7d6bf4ada086665f4dd2da0277976e7bad03e32d486dda628df`.
The unchanged image entrypoint retained all 18 full discovery schemas, empty
resource/template/prompt lists, all three curation refusal envelopes, SDK
validation errors and idle EOF. Two actual SSH sessions created two independent
MCP processes; closing one left the other able to ping and the isolated API
live. Per-process idle RSS was about 69,350 KiB in this fixture, without real
service/model imports or database pools; this is not an ingestion memory budget.

The guarded-double phase also passed capture serialization, original-ID
cancellation, active EOF, local SSH SIGKILL, owned server SSH child SIGKILL and
fresh reconnection, with no remaining MCP process within the probe's bounded
poll. All 12 launcher calls retained exact pinned Compose arguments and no PTY.
Unknown/changed host keys and absent client keys each failed noninteractively
with exit 255 and empty stdout. No launcher or SDK defect was demonstrated.

The native macOS SSH daemon ran unprivileged on a dynamic 127.0.0.1 port with
task-private generated host/client keys and strict known_hosts. The API fixture
had no network or published ports and ran with lifespan disabled: its liveness
does not establish deployment readiness. No real DB/provider/parser work,
second physical host, packet-loss simulation or Claude/Cursor UI was exercised.
Cleanup verified and removed only owned resources. Exact reproduction, host/
client versions and remaining human/system checks are recorded in the
[run evidence](../history/server-m4-ssh-2026-11-15.md); D5 remains open.

# HTTP API

Lucid exposes a JSON HTTP API (FastAPI + uvicorn) that the web UI calls in
all split deployments. Every endpoint is a thin adapter over an existing
service function; the routes serve JSON only, mounted under `/api`.

## Running

```bash
task backend:up        # Docker Postgres + API + worker
task api -- --reload   # manual local API process against DATABASE_URL
```

Equivalent direct invocations:

```bash
uv run lucid-api
uv run uvicorn lucid.api.app:app --host 127.0.0.1 --port 8000
```

For the normal local flow, use `task backend:up`. `task api` is the manual
path: it expects a running Postgres and a valid `DATABASE_URL`, then serves
interactive API docs at
`http://127.0.0.1:8000/docs`.

CORS is enabled for the Vite dev server origins and the Tauri desktop shell
origins (`http://localhost:5173`, `http://127.0.0.1:5173`,
`http://tauri.localhost` on Windows/Android, `tauri://localhost` on
macOS/Linux/iOS).

## Conventions

- UUIDs serialize as strings; enums serialize as their `.value`
  (e.g. `status: "ready"`, `disposition: "quarantined"`).
- Errors return `{"error": {"code": "<str>", "message": "<str>"}}` with the
  matching HTTP status — never a bare 500 HTML page.
- Request bodies are JSON except `POST /api/ingest/file`, which is multipart.

## Routes

All paths are prefixed with `/api`. This table is a selection; the running
backend's `/docs` lists the complete current schema.

| Method + path | Wraps | Notes |
|---|---|---|
| `GET /bootstrap` | — | Product handshake for frontend onboarding. Returns backend version, API compatibility version, capability flags, and supported stream kinds. |
| `GET /capabilities` | — | Feature flags include `triage=true`, `handled_state=true`, `dev_streams=true` and `graph_viz=false`; association availability is configuration-dependent. |
| `GET /inbox?segment&stream&cursor&limit` | `triage.service.get_inbox_feed` | `segment=all`, `archived`, or `snoozed` lists indexed inbox-stream documents. Focus excludes future snoozes; Snoozed lists schedules next-due first. |
| `POST /inbox/{id}/snooze` | `docs.service.snooze_inbox_document` | Creates/replaces a future RFC 3339 schedule using `snoozed_until` and `expected_snoozed_until` optimistic-concurrency values. |
| `DELETE /inbox/{id}/snooze` | `docs.service.cancel_inbox_snooze` | Cancels exactly the supplied `expected_snoozed_until`; stale schedules return `409 snooze_changed`. |
| `GET /library?source_type&status&entity&from&to&cursor&limit` | `docs.service.query_library` | Filtered document list, newest-first. `from`/`to`/`cursor` are ISO-8601 datetimes; `cursor` is keyset pagination on `created_at`. |
| `GET /documents/{id}` | `docs.service.get_document` | Document detail with summary, source kind, and metadata. |
| `GET /documents/{id}/entities` | `graph.service.get_document_entities` | Entities extracted from the document. |
| `GET /documents/{id}/links` | `graph.service.get_document_links` | Typed links (incoming + outgoing). |
| `GET /documents/{id}/understanding` | Understanding service | Current analysis and stage outcomes; raw diagnostics require `include_raw=true`. |
| `POST /documents/{id}/understanding/retry` | Understanding service | Queue analysis retry; `stage` can be `all`, `extraction`, `summary`, or `entities`. |
| `POST /documents/{id}/reprocess` | Ingest/Understanding services | Retry a failed document's appropriate stage; returns 202 with its updated state. |
| `DELETE /documents/{id}` | `docs.service.delete_document` | Deletes the document; derived rows cascade. |
| `POST /search` | `query.service.search` | Body `{query, limit?, source_type?}` → `SearchResult[]`. |
| `POST /answer` | `query.service.answer` | Body `{question, limit?, source_type?}` → `{answer, citations[]}`. |
| `GET /entities?query&type&limit` | `graph.service.get_entities` | Entity list. |
| `GET /entities/{id}` | `graph.service.get_entity_detail` | `{entity, documents[], connected_entities[]}` — connected = co-occurring entities. |
| `GET /streams` | Stream/queue services | All configured streams with secret-free capture and native `sync_status` fields. |
| `POST /streams` | `streams.setup.connect_source` | Body `{kind, url, title?, config?, poll_interval_seconds?}`. RSS only: validate feed, persist, and durably queue first poll atomically. |
| `POST /streams/email` | `streams.setup.connect_source` | Validate IMAP TLS/auth/mailbox access without bodies, then atomically persist encrypted password/capture policy and queue first poll. |
| `POST /streams/github` | `streams.setup.connect_source` | Validate token/repository read access, then atomically persist encrypted token and queue first poll. |
| `POST /streams/jira` | `streams.setup.connect_source` | Validate identity/project/JQL access, then atomically persist encrypted token and queue first poll. |
| `POST /streams/privacy` | Privacy setup | Connect the read-only Privacy source; see the [Privacy guide](privacy-source.md). |
| `GET /streams/plaid/config`, `POST /streams/plaid/connect` | Plaid setup | Check configuration and begin Link; see the [Plaid guide](plaid-source.md) for account selection and recovery. |
| `POST /streams/slack/oauth/start` | Slack OAuth adapter | Begins configured Slack authorization; requires backend client configuration. |
| `GET /streams/slack/oauth/callback` | Slack OAuth/stream services | Exchanges the code and creates a disabled stream pending channel selection. |
| `PATCH /streams/{id}/slack-channels` | Slack setup service | Validate selected channel access, then atomically activate and queue first snapshot; OAuth alone remains inactive. |
| `PATCH /streams/{id}` | `streams.service.update_stream` | Body `{enabled?, poll_interval_seconds?}`. |
| `DELETE /streams/{id}` | `streams.service.delete_stream` | Unsubscribe; documents retained but unlinked. |
| `POST /streams/{id}/poll` | Stream polling services | Force a supported stream poll now. |
| `POST /streams/{id}/reset-cursor` | `streams.service.reset_stream_cursor` | Clear the stream cursor. |
| `POST /ingest/url` | `ingest.service.ingest_url` | Body `{url}`. |
| `POST /ingest/note` | `ingest.service.ingest_note` | Body `{text, title?}`. |
| `POST /ingest/file` | `ingest.service.ingest_file` | Multipart upload (`file` field). |
| `POST /inbox/{ledger_id}/admit` | `triage.service.admit_quarantined` | Admit a quarantined ledger item; returns the created document. |
| `POST /inbox/{ledger_id}/reject` | `triage.service.reject_quarantined` | Body `{reason}`; records the review decision on the ledger row. |

Archive and unarchive operations are available at `POST /inbox/{id}/archive`
and `POST /inbox/{id}/unarchive`, with batch variants at `/inbox/archive` and
`/inbox/unarchive`. Captured documents stay processing until required
Understanding completes; a successful provider poll alone does not mean ready.

## Running the web UI in HTTP mode

By default the dev server uses the split runtime and asks the user for a backend
origin on first launch. The simplest live-backend flow is:

```bash
task backend:up
task web:dev
```

Then open `http://127.0.0.1:5173` and enter `http://127.0.0.1:8000` during
onboarding.

For a manual fixed-port API flow instead:

```bash
# 1. Start a Postgres yourself and export DATABASE_URL
task db:migrate
task api

# 2. In a second terminal, start the Vite dev server.
task web:dev
```

Open `http://127.0.0.1:5173` and enter the backend origin during onboarding.

**Env vars**

| Variable | Default | Purpose |
|---|---|---|
| `VITE_DATA_CLIENT` | `http` | Set to `mock` to force the in-repo mock client |

## Tests

Smoke tests for every route group live in `tests/test_api.py` and run as part of
`task test:db`. They use httpx's `ASGITransport` (the async-native equivalent of
FastAPI's `TestClient`) against a dedicated Postgres test database provisioned by
`tests/conftest.py`.

Source setup is bounded and returns `source_validation_failed` (400),
`sync_queue_unavailable` (503, source/secret rolled back), or `stream_exists`
(409) on failure. Successful create/activation responses report `sync_status` as
`queued`; listings resolve queued/running/completed/failed/disabled/idle from the
native queue and source outcomes. Source creation never performs full sync in
the HTTP request. See [source setup and isolated verification](source-setup.md).

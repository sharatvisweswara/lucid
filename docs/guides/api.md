# HTTP API

Hermione exposes a JSON HTTP API (FastAPI + uvicorn) that the web UI calls in
phase 2. Every endpoint is a thin adapter over an existing service function; the
routes serve JSON only, mounted under `/api`.

## Running

```bash
task api            # serves /api on http://127.0.0.1:8000
task api -- --reload   # auto-reload during development
```

Equivalent direct invocations:

```bash
uv run hermione-api
uv run uvicorn hermione.api.app:app --host 127.0.0.1 --port 8000
```

For the normal local flow, use `task up` and let Hermione manage its embedded
Postgres and API together. `task api` is the manual path: it expects a running
Postgres and a valid `DATABASE_URL`, then serves interactive API docs at
`http://127.0.0.1:8000/docs`.

CORS is enabled for the Vite dev server origins (`http://localhost:5173` and
`http://127.0.0.1:5173`).

## Conventions

- UUIDs serialize as strings; enums serialize as their `.value`
  (e.g. `status: "ready"`, `disposition: "quarantined"`).
- Errors return `{"error": {"code": "<str>", "message": "<str>"}}` with the
  matching HTTP status — never a bare 500 HTML page.
- Request bodies are JSON except `POST /api/ingest/file`, which is multipart.

## Routes

All paths are prefixed with `/api`.

| Method + path | Wraps | Notes |
|---|---|---|
| `GET /capabilities` | — | Feature flags: `triage`, `handled_state`, `dev_streams`, `graph_viz`. Currently `triage=true`, the rest `false`. |
| `GET /inbox?segment&stream&cursor&limit` | `triage.service.get_inbox_feed` | `segment=all` (or `?stream=<uuid>`) lists indexed stream documents newest-first; `segment=quarantine` lists quarantined ledger rows. |
| `GET /library?source_type&status&entity&from&to&cursor&limit` | `docs.service.query_library` | Filtered document list, newest-first. `from`/`to`/`cursor` are ISO-8601 datetimes; `cursor` is keyset pagination on `created_at`. |
| `GET /documents/{id}` | `docs.service.get_document` | Document detail with summary, source kind, and metadata. |
| `GET /documents/{id}/entities` | `graph.service.get_document_entities` | Entities extracted from the document. |
| `GET /documents/{id}/links` | `graph.service.get_document_links` | Typed links (incoming + outgoing). |
| `POST /documents/{id}/reprocess` | `ingest.service.reprocess_document` | Re-runs the pipeline in place; returns the updated document. |
| `DELETE /documents/{id}` | `docs.service.delete_document` | Deletes the document; derived rows cascade. |
| `POST /search` | `query.service.search` | Body `{query, limit?, source_type?}` → `SearchResult[]`. |
| `POST /answer` | `query.service.answer` | Body `{question, limit?, source_type?}` → `{answer, citations[]}`. |
| `GET /entities?query&type&limit` | `graph.service.get_entities` | Entity list. |
| `GET /entities/{id}` | `graph.service.get_entity_detail` | `{entity, documents[], connected_entities[]}` — connected = co-occurring entities. |
| `GET /streams` | `streams.service.get_streams` | Stream list with status fields. |
| `POST /streams` | `streams.service.create_stream` | Body `{kind, url, title?, config?, poll_interval_seconds?}`. **Passwords are never accepted** — email credentials are CLI-only. |
| `PATCH /streams/{id}` | `streams.service.update_stream` | Body `{enabled?, poll_interval_seconds?}`. |
| `DELETE /streams/{id}` | `streams.service.delete_stream` | Unsubscribe; documents retained but unlinked. |
| `POST /streams/{id}/poll` | `poll_rss_stream` / `poll_email_stream` | Force a poll now. |
| `POST /ingest/url` | `ingest.service.ingest_url` | Body `{url}`. |
| `POST /ingest/note` | `ingest.service.ingest_note` | Body `{text, title?}`. |
| `POST /ingest/file` | `ingest.service.ingest_file` | Multipart upload (`file` field). |
| `POST /inbox/{ledger_id}/admit` | `triage.service.admit_quarantined` | Admit a quarantined ledger item; returns the created document. |
| `POST /inbox/{ledger_id}/reject` | `triage.service.reject_quarantined` | Body `{reason}`; records the review decision on the ledger row. |

## Known gaps

- **`handled_state` (archive / read / unread)** is not implemented. It needs a
  new column on `documents` plus an Alembic migration, which is a separate pending
  decision. `POST /inbox/{id}/archive` is intentionally omitted and
  `GET /capabilities` returns `handled_state: false`. See the
  `TODO(handled_state)` marker in `src/hermione/api/routers/inbox.py`.

## Running the web UI in HTTP mode

By default the dev server uses mock data. The simplest live-backend flow is:

```bash
task up:dev
```

That starts the embedded Postgres, API, worker, and Vite dev server together,
with the UI pointed at the dynamically allocated API port.

For a manual fixed-port API flow instead:

```bash
# 1. Start a Postgres yourself and export DATABASE_URL
task db:migrate
task api

# 2. In a second terminal, start the Vite dev server in HTTP mode.
cd web
VITE_DATA_CLIENT=http npm run dev
```

Open `http://localhost:5173` — all data requests go to the live backend.

**Env vars**

| Variable | Default | Purpose |
|---|---|---|
| `VITE_DATA_CLIENT` | (mock) | Set to `http` to enable the real HTTP client |
| `VITE_API_BASE_URL` | `/api` | Override if the API is not at the default proxy path |

## Tests

Smoke tests for every route group live in `tests/test_api.py` and run as part of
`task test`. They use httpx's `ASGITransport` (the async-native equivalent of
FastAPI's `TestClient`) against the shared test-DB fixtures in `tests/conftest.py`.

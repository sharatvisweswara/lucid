# Architecture

last-updated-commit: 8bb9e91d47a6aa4d2306419e2e1d9739408dff3c
verified-at-commit:  8bb9e91d47a6aa4d2306419e2e1d9739408dff3c
scan_status: PARTIAL

This is a scoped architecture map. It covers the retrieval path touched by the
hybrid search relevance work and the stream/RSS path touched by the RSS title
fix, and should grow as other areas are modified.

## Component Index

| Component | Canonical paths | Purpose |
|---|---|---|
| Query service | `src/hermione/query/`, `src/hermione/api/routers/query.py`, `src/hermione/mcp/server.py`, `src/hermione/cli/app.py` | Search, chunk retrieval, and source-backed answers. |
| Knowledge schema | `src/hermione/models/knowledge.py`, `migrations/versions/` | Documents, chunks, summaries, embeddings, and retrieval indexes. |
| Stream service | `src/hermione/streams/`, `src/hermione/api/routers/streams.py`, `src/hermione/models/knowledge.py` | Stream CRUD, titles, polling, and subscription state. |
| RSS ingest adapter | `src/hermione/ingest/streams/rss.py` | Feed parsing, SSRF guard checks, and entry acquisition. |
| Email ingest normalization | `src/hermione/ingest/streams/imap.py`, `src/hermione/ingest/normalize.py`, `src/hermione/ingest/service.py`, `src/hermione/llm.py`, `src/hermione/cli/app.py` | IMAP/local EML MIME body selection, email HTML-to-markdown normalization, and LLM cleanup before chunking. |
| Web settings / connector UI | `web/src/pages/SettingsPage.tsx`, `web/src/components/shell/command-center/ConnectorConfigView.tsx` | Stream settings and RSS connector creation UI. |
| Intelligence chat | `src/hermione/chat/`, `src/hermione/api/routers/intelligence.py`, `src/hermione/models/knowledge.py`, `web/src/pages/IntelligencePage.tsx`, `web/src/components/intelligence/ChatThread.tsx`, `web/src/data/` | Durable chat conversations, Agno agent orchestration, and the Intelligence page chat flow. |
| Instance launcher | `src/hermione/launcher.py`, `src/hermione/cli/app.py`, `tests/conftest.py`, `tests/test_launcher.py`, `Taskfile.yml`, `docs/guides/dev-setup.md`, `docs/guides/api.md` | Local runtime boot, embedded Postgres lifecycle, per-instance env generation, and test database bootstrapping. |
| Desktop shell | `src-tauri/`, `web/`, `web/assets/hermione-icon-master.*`, `web/scripts/derive-icons.mjs`, `src/hermione/launcher.py`, `src/hermione/cli/app.py` | Tauri desktop window that loads the built web UI, syncs prepared app icon assets with generated fallbacks, and delegates backend lifecycle to the existing Hermione launcher sidecar. |

## Query service

The public search surfaces are thin adapters. The HTTP API, MCP server, CLI, and
intelligence worker call `hermione.query.service`; they do not own ranking logic.
The service embeds the query, asks Postgres for vector and full-text candidates,
fuses those candidates, deduplicates to one best chunk per document, and returns
document-level results. RAG answers use `search_chunks` over the same ranking
path before calling the LLM layer.

## Knowledge schema

Documents store source metadata, lifecycle status, normalized markdown, and an
optional summary row. Chunks store ordered text, structure metadata, and an
optional pgvector embedding. Retrieval stays in Postgres: pgvector handles dense
candidate retrieval and Postgres full-text search handles lexical matches.

## Stream service

The stream service owns stream CRUD and uses the shared `Stream` ORM model.
RSS stream creation now resolves the feed title on the backend when the caller
omits one, so all clients persist the same label.

## RSS ingest adapter

The RSS adapter handles feed parsing, SSRF guard checks for direct fetches, and
entry acquisition. It also captures `feed_title` in per-item metadata for
downstream document processing.

## Email ingest normalization

The IMAP adapter parses raw RFC822 messages and emits one body into the shared
ingest pipeline with email-specific metadata. The CLI can also ingest local
`.eml` files directly through `hermione ingest eml <file...>`, bypassing mailbox
configuration while reusing the same pipeline. Body selection is based on
readability, not MIME preference alone: useful HTML can replace empty or stubby
plain text. Email HTML is normalized into markdown by an email-specific path,
which strips hidden preheaders, Outlook conditional-comment scaffolding, retail
navigation, footer boilerplate, and common tracking redirects before the pipeline
runs a single LLM cleanup pass. The deterministic cleanup keeps the fallback
reader text compact even when the local model returns an empty cleanup.

Email attachments are not stored as opaque blobs on the parent message. Supported
PDF, DOC, and DOCX attachments are ingested as normal documents through the same
pipeline, tagged with parent-email metadata, and connected back to the email with
a typed `attachment` link. This keeps the core user flow simple: the email is
readable, and each useful attachment is searchable as first-class corpus content.

## Web settings / connector UI

The web UI renders stream rows from the API and falls back to `stream.url` when
`stream.title` is absent. RSS connector creation submits only the feed URL; the
server now enriches the stream title.

## Intelligence chat

Ask and Search stay modeled as async, deduplicated one-shot jobs in
`intelligence_sessions`. Chat is a separate shape: append-only conversation
state with stored user and assistant messages. The HTTP layer stays thin and
routes chat requests into a dedicated service that owns transcript building,
conversation persistence, retry behavior, and recent-rail shaping.

The chat runtime is one Agno agent with a small whitelist of corpus tools. Agno
owns the model loop and tool calling, but Hermione owns the durable product
state: conversation rows, message rows, citations, and tool traces all live in
Hermione tables. Tool calls wrap the existing query and graph services rather
than exposing raw SQL or arbitrary execution.

The web UI still goes through the `DataClient` seam. The Intelligence page uses
URL state to decide whether it is showing an ask/search session or a chat
conversation, and the Recent Intelligence rail renders both from one API union.

Chat now also has an SSE turn path for both new and existing conversations.
The service persists the user message immediately, marks the conversation
`processing`, then streams a compact Hermione event vocabulary: thinking deltas,
tool-call lifecycle events, assistant text deltas, and one terminal completion
or failure event. Only the final assistant message is stored; pre-answer
thinking and tool progress remain transient UI state. The web chat view keeps
that transient state outside the durable conversation cache and collapses the
activity panel as soon as assistant text begins streaming.

## Instance launcher

Hermione's local runtime now owns its Postgres process directly instead of
delegating to Docker Compose. `hermione up` resolves an instance data root,
starts one embedded `pgembed` Postgres under a per-instance cache path without
spaces, creates the application database if needed, writes a per-instance
`.env`, runs Alembic, and then launches the API and worker against that
generated `DATABASE_URL`.

The important boundary stays simple: the rest of the app only sees a normal
SQLAlchemy URL, even though on macOS and Linux it points at a Unix socket. Test
setup mirrors the same shape. The session fixture boots one temporary embedded
server, creates `hermione_test`, enables `vector`, and patches the shared DB
session factory so unit and service tests no longer depend on an external Docker
database.

## Desktop shell

The desktop app is a thin Tauri shell around the existing web UI. Tauri owns the
native window and app lifecycle, while Hermione's Python launcher remains the
single backend orchestrator for embedded Postgres, migrations, the FastAPI API,
and background workers.

The sidecar boundary is intentionally one command: start the backend and report
the API URL. The web bundle talks to that local API through the same HTTP data
client it already uses in development, so desktop packaging does not create a
second API adapter or a second database lifecycle.

# Architecture

last-updated-commit: d6956063ac7388f9e2533137ee56ffba8d29bfaa
verified-at-commit:  d6956063ac7388f9e2533137ee56ffba8d29bfaa
scan_status: PARTIAL

This is a scoped architecture map. It covers the retrieval path touched by the
hybrid search relevance work and the stream/RSS path touched by the RSS title
fix, and should grow as other areas are modified.

## Component Index

| Component | Canonical paths | Purpose |
|---|---|---|
| Query service | `src/hermione/query/`, `src/hermione/api/routers/query.py`, `src/hermione/mcp/server.py`, `src/hermione/cli/app.py` | Search, chunk retrieval, and source-backed answers. |
| Knowledge schema | `src/hermione/models/knowledge.py`, `migrations/versions/` | Documents, chunks, summaries, embeddings, and retrieval indexes. |
| Stream service | `src/hermione/streams/`, `src/hermione/api/routers/streams.py`, `src/hermione/models/knowledge.py`, `src/hermione/secrets.py` | Stream CRUD, titles, polling, subscription state, and encrypted connector credentials. |
| RSS ingest adapter | `src/hermione/ingest/streams/rss.py` | Feed parsing, SSRF guard checks, and entry acquisition. |
| Email ingest normalization | `src/hermione/ingest/streams/imap.py`, `src/hermione/ingest/normalize.py`, `src/hermione/ingest/service.py`, `src/hermione/llm.py`, `src/hermione/cli/app.py` | IMAP/local EML MIME body selection, email HTML-to-markdown normalization, and LLM cleanup before chunking. |
| Web settings / connector UI | `web/src/pages/SettingsPage.tsx`, `web/src/components/shell/command-center/ConnectorConfigView.tsx` | Stream settings and RSS connector creation UI. |
| Intelligence chat | `src/hermione/chat/`, `src/hermione/api/routers/intelligence.py`, `src/hermione/models/knowledge.py`, `web/src/pages/IntelligencePage.tsx`, `web/src/components/intelligence/ChatThread.tsx`, `web/src/data/` | Durable chat conversations, Agno agent orchestration, and the Intelligence page chat flow. |
| Backend deployment | `docker-compose.yml`, `Dockerfile`, `scripts/docker/`, `Taskfile.yml`, `src/hermione/config.py`, `docs/guides/dev-setup.md`, `docs/guides/api.md` | Split backend runtime: Dockerized Postgres, API, and worker processes plus local task wiring. |
| Client runtime | `web/src/data/`, `web/src/pages/BackendOnboardingPage.tsx`, `web/src/pages/SettingsPage.tsx`, `src/hermione/cli/`, `src-tauri/`, `web/package.json` | Endpoint selection, runtime backend onboarding, CLI HTTP client behavior, and the sidecar-free desktop shell. |
| E2E harness | `scripts/e2e/`, `web/e2e/`, `web/playwright.config.ts`, `Taskfile.yml`, `.gitignore` | Deterministic end-to-end orchestration: disposable database reset, seeded inbox/quarantine coverage, local fixture services, and browser evidence in a root artifact directory. |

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
optional pgvector embedding. Stream credentials now live in a separate
`encrypted_secrets` table, with stream rows holding only an FK. Retrieval stays
in Postgres: pgvector handles dense candidate retrieval and Postgres full-text
search handles lexical matches.

## Stream service

The stream service owns stream CRUD and uses the shared `Stream` ORM model.
RSS stream creation resolves the feed title on the backend when the caller omits
one, so all clients persist the same label. Secret-backed connectors now store
their password or token as an encrypted row in Postgres and keep only a
`secret_id` on the stream itself; runtime adapters decrypt only at the point of
use, with legacy keyring lookup preserved as a compatibility fallback.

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
reader text compact even when the local model returns an empty cleanup. IMAP
password resolution now comes through the shared encrypted secret store instead
of being hard-wired to the local OS keyring.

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

## Backend deployment

Hermione now treats the backend as a normal service boundary. Local development
uses Docker Compose: one Postgres container with a named volume for persistence,
one API container, one worker container, and an optional web container for the
same-machine browser client. Migrations run explicitly through a `migrate`
service before API and worker startup. The web service builds the Vite app once
and serves it as a static client on port 4173; it does not proxy API requests
or collapse the split boundary. The default local connection string stays
simple: `postgresql+psycopg://hermione:hermione@localhost:19432/hermione`.

Tests mirror the split boundary instead of booting Postgres in-process. The
session fixture provisions a dedicated Postgres test database on the configured
server, enables `vector`, creates the ORM schema, and patches the shared DB
session factory to point at that isolated database.

## Client runtime

Frontends do not own backend lifecycle anymore. The web app and Tauri shell both
start as clients, prompt the user for a backend origin, verify `/api/bootstrap`,
then mount an HTTP `DataClient` against that endpoint. The CLI follows the same
model through a small endpoint config file and an HTTP wrapper over `/api`. The
web client also accepts a build-time default backend origin so the Compose-served
browser app can suggest `http://127.0.0.1:8000` on first launch without baking
deployment behavior into the HTTP client itself.

This keeps the product boundary clean: one backend service, many clients. The
desktop app is only a shell around the built web app; it does not manage a
sidecar or a second database path.

## E2E harness

The e2e path is a thin wrapper around the real product surfaces, not a test-only
app mode. `scripts/e2e/run.mjs` resets a dedicated `hermione_e2e` database,
applies migrations, seeds one inbox row plus one quarantined ledger row, starts
the real API and worker, points Hermione's existing OpenAI-compatible clients at
`scripts/e2e/fake_openai_server.mjs`, serves local-only fixture content, then
runs Playwright in `web/e2e/`.

Artifacts stay outside the product tree in the ignored root directory
`.e2e-artifacts/`. Screenshots are saved every run as evidence first; traces and
videos stay off until the suite needs deeper failure forensics.

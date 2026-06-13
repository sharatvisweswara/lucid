# Architecture

last-updated-commit: f2e215da273b00686593e96be48ffd995309acc8
verified-at-commit:  f2e215da273b00686593e96be48ffd995309acc8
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
| Web settings / connector UI | `web/src/pages/SettingsPage.tsx`, `web/src/components/shell/command-center/ConnectorConfigView.tsx` | Stream settings and RSS connector creation UI. |
| Intelligence chat | `src/hermione/chat/`, `src/hermione/api/routers/intelligence.py`, `src/hermione/models/knowledge.py`, `web/src/pages/IntelligencePage.tsx`, `web/src/components/intelligence/ChatThread.tsx`, `web/src/data/` | Durable chat conversations, Agno agent orchestration, and the Intelligence page chat flow. |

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

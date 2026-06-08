# Roadmap

## Milestone 0: Foundation ✓

Get the core infrastructure working end-to-end with no real features yet.

- [x] Database schema for knowledge objects, chunks, and embeddings
- [x] Alembic migrations wired up and running against Postgres + pgvector
- [x] Background worker infrastructure (framework choice, job dispatch)
- [x] Basic CLI skeleton with subcommands
- [x] MCP server skeleton that starts and responds to tool listings
- [x] Configuration and logging

## Milestone 1: Core Corpus ✓

Ingest content, generate summaries, and query it back.

- [x] Ingest pipeline for URLs, PDFs, markdown, DOCX, plain text, and short notes
- [x] Content normalization to canonical markdown representation
- [x] Chunking and embedding generation
- [x] Summary and key takeaway generation per item
- [x] Hybrid retrieval: vector search + full-text search + metadata filtering
- [x] Reranking over retrieved candidates
- [x] MCP tools for ingestion and querying
- [x] CLI commands for ingestion and querying

## Milestone 2: GraphRAG-lite ✓

Connect ideas across documents with entities and typed relationships.

- [x] Entity extraction (people, organizations, projects, topics, etc.)
- [x] Typed relationship extraction (supports, contradicts, references, same-topic)
- [x] Entity and relationship storage in Postgres
- [x] Relationship-aware query expansion during retrieval
- [x] MCP tools for entity traversal and relationship queries
- [x] CLI commands for exploring entities and connections

## Milestone 3: Personal Streams

Expand the corpus beyond documents into ongoing activity.

- RSS feed ingestion with polling
- Email ingestion
- Calendar event ingestion
- Mutable-item support: re-ingest items that change after first ingestion, gated by content hash (see `plans/dev-streams.md`)
- GitHub ingestion (issues, PRs, reviews, releases) as mutable items
- Jira ingestion (issues, comments, status changes) as mutable items
- Source-specific metadata preservation (threads, senders, attendees, dates)
- Cross-source relationship discovery (e.g., email references a document discussed in a meeting; GitHub PR ↔ Jira ticket reference links)
- Stream item triage: admission control and stream-specific labeling (see `plans/stream-triage.md`)
- Selective email capture by user signal (label/star/folder): for capture-mode email streams, ingest only messages the user marks important in their own mail client rather than the whole mailbox. Requires re-evaluating items already seen and discarded — if a message was polled, judged unimportant, and skipped, later starring it must trigger ingestion this time. That breaks the current insert-or-skip dedup assumption (a seen `external_id` is permanently skipped), so the ledger must distinguish "skipped, may return" from "done," and a changed importance signal must re-open admission. Related to the mutable-item model in `plans/dev-streams.md`, but the trigger is a metadata/importance change, not a content change. Independent of the inbox-mode/archive work.
- Aspirational: Slack ingestion, gated on triage being proven on lower-noise sources

## Milestone 4: Exploration UX

Purpose-built interface for navigating and discovering knowledge.

- [x] UI approach decided: local web app served by the backend (native deferred)
- [x] FastAPI HTTP API (`src/hermione/api/`) wrapping the service functions
- [x] React web app: inbox-first three-pane shell, item detail, Ask, Library, entity pages
- [x] Search and filter UI beyond what MCP clients provide
- Graph visualization for entities and relationships (entity pages exist; force-directed view pending)
- Timeline views across source types
- Collection and workspace management
- Handled-state (archive / read / unread) so the inbox can reach empty — needs a `documents` column + migration

The web UI and API design is documented in `docs/architecture/web-ui.md`; the route
reference and run instructions in `docs/guides/api.md`.

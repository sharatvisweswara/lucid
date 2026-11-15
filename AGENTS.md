# AGENTS.md

This file provides guidance to Codex (Codex.ai/code) when working with code in this repository.

## Project Overview

Hermione is a private, single-user, local-first knowledge engine. It ingests heterogeneous content (URLs, PDFs, markdown, DOCX, XLSX, notes, audio/video), normalizes everything into canonical knowledge objects, enriches them with AI (summaries, entities, relationships), and exposes the corpus two ways: through an MCP server for AI clients, and through a local web UI (served by a FastAPI HTTP API) for human exploration.

The full product vision is in `docs/vision.md`.

## Architectural Decisions (Settled)

- **Language**: Python
- **Database**: Postgres + pgvector (relational, metadata, and vector storage unified)
- **Integration surface**: MCP server as the interoperability layer for AI clients; a local web UI on a thin FastAPI HTTP API (`src/hermione/api/`) for human exploration. Both wrap the same service functions — neither holds business logic. See `docs/architecture/web-ui.md`.
- **Retrieval**: Hybrid (vector + full-text + metadata filtering) with RRF reranking
- **Graph strategy**: GraphRAG-lite in Postgres (entities and typed relationships stored as relational data, no separate graph DB)
- **Processing model**: Async background workers via procrastinate (Postgres-backed task queue)
- **DB driver**: psycopg (v3), used by both SQLAlchemy and procrastinate
- **AI models**: Local-first via Ollama (OpenAI-compatible API), with OpenRouter for expensive tasks. No direct OpenAI/Anthropic API key dependency.
- **Document parsing**: Docling (PDF, DOCX, XLSX, HTML, images) + trafilatura (web content extraction for URLs)

## Key Components

| Component | Purpose |
|---|---|
| MCP server | Exposes tools and resources to AI clients |
| HTTP API (`src/hermione/api/`) | FastAPI layer under `/api`; thin JSON adapters over the service functions for the web UI |
| Web UI (`web/`) | React + TypeScript app; inbox-first three-pane shell over a typed `dataClient` seam (mock or HTTP) |
| Ingest service | Accepts content from files, URLs, notes, feeds, email, calendar |
| Background workers | Async parsing, transcription, enrichment, indexing |
| Query service | Hybrid retrieval, reranking, source-backed answers |
| Relationship service | Entities, typed links, document connections |

## Processing Pipeline

Source item → Acquire → Convert (Docling) → Store canonical JSON → Derive markdown → Chunk (structure-aware) → Embed → Summarize → Extract entities → Extract relationships → Index/Store → Queryable

## Phase Plan

1. Core document/note/URL ingestion, summaries, hybrid retrieval
2. Entity extraction, typed document links, relationship-aware retrieval
3. RSS, email, calendar ingestion
4. Local web UI (inbox-first, three-pane) on the HTTP API; richer exploration, with dedicated graph UX still to come

## Database Schema

Five core tables: `sources` (type lookup), `documents` (raw + normalized content, canonical JSON, status, metadata), `summaries` (per-document markdown), `chunks` (text + vector embedding + structural metadata, ordered by position, with full-text search index), `links` (typed document-to-document relationships with score and evidence). Managed via Alembic migrations in `migrations/versions/`.

Documents track processing status (`pending` → `processing` → `ready` | `failed`). The `raw_content` column stores original bytes; `normalized_content` stores derived markdown; `canonical_json` stores the `DoclingDocument` dict (null for notes and URL content). Chunks carry `section_path`, `chunk_type`, and `page` from Docling's structure-aware chunker. Vector dimensions are unconstrained to support any embedding model.

## Dev Commands

All common commands are in `Taskfile.yml` and run via `task <name>`. Key ones:

| Task | Command |
|---|---|
| Install dependencies | `task setup` |
| Run tests | `task test` |
| Lint + test | `task check` |
| Format code | `task format` |
| Start database | `task db:up` |
| Apply migrations | `task migrate` |
| New migration | `task migrate:new -- "description"` |
| Reset database | `task db:reset` |
| Run CLI | `task cli` |
| Run MCP server | `task mcp` |
| Run HTTP API | `task api` |

## Documentation

All documentation lives under `docs/` except `AGENTS.md` (which stays at root by convention).

| Directory | What goes here | Examples |
|---|---|---|
| `docs/` (root) | Top-level product docs | `vision.md`, `roadmap.md` |
| `docs/architecture/` | Design documents and architecture decisions | Pipeline design, ADRs, system diagrams |
| `docs/plans/` | Implementation plans for upcoming work | Migration plans, integration plans |
| `docs/guides/` | How-to guides for development and usage | Dev setup, CLI usage, MCP server usage |
| `docs/future/` | Ideas and improvements to revisit later | Parked research, speculative features |
| `docs/history/` | Superseded docs kept for context | Original scaffold proposal, retired designs |

Rules:
- Don't put docs at the project root. `AGENTS.md` is the only exception.
- Plans move to `history/` once the work is complete.
- Architecture docs describe how the system works or why it was designed that way. They stay current.
- Guides describe how to do something. They stay current.
- Future docs are time-stamped implicitly by git. Revisit or delete when acted on.

## Roadmap Management

When asked to act as product manager, maintain the roadmap, prioritize work, or
drive the project, read `docs/guides/roadmap-management.md` first. Treat
`docs/roadmap.md` as the product source of truth, use `docs/plans/` for
implementation-ready work, and move completed plans to `docs/history/` only
after verification.

## Worker Orchestration

When dispatching supervised workers from this repo, read
`docs/guides/orca-orchestration.md` before using Orca. It records the working
command sequence, required escalation behavior, and pitfalls from the successful
roadmap-worker dispatch on 2026-07-30.

## GitHub Ownership

All Hermione GitHub repositories, issues, pull requests, Actions, releases and
GHCR packages belong under the user's personal `SharatVisweswara` namespace
(canonical GitHub login `sharatvisweswara`). Never use the user's work
organization for this app. Use explicit repository/owner arguments, verify the
owner before remote writes, and ask the user if the intended destination is
unclear. The selected image distribution policy is private GHCR packages.

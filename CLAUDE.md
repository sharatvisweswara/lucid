# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Hermione is a private, single-user, local-first knowledge engine. It ingests heterogeneous content (URLs, PDFs, markdown, DOCX, XLSX, notes, audio/video), normalizes everything into canonical knowledge objects, enriches them with AI (summaries, entities, relationships), and exposes the corpus through an MCP server so any compatible AI client can query it.

The full product vision is in `VISION.md`.

## Architectural Decisions (Settled)

- **Language**: Python
- **Database**: Postgres + pgvector (relational, metadata, and vector storage unified)
- **Integration surface**: MCP server as the interoperability layer — no tightly coupled UI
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
4. Dedicated graph UX and richer exploration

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

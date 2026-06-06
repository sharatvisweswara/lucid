# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Hermione is a private, single-user, local-first knowledge engine. It ingests heterogeneous content (URLs, PDFs, markdown, DOCX, XLSX, notes, audio/video), normalizes everything into canonical knowledge objects, enriches them with AI (summaries, entities, relationships), and exposes the corpus through an MCP server so any compatible AI client can query it.

The full product vision is in `VISION.md`.

## Architectural Decisions (Settled)

- **Language**: Python
- **Database**: Postgres + pgvector (relational, metadata, and vector storage unified)
- **Integration surface**: MCP server as the interoperability layer — no tightly coupled UI
- **Retrieval**: Hybrid (vector + full-text + metadata filtering) with reranking
- **Graph strategy**: GraphRAG-lite in Postgres (entities and typed relationships stored as relational data, no separate graph DB)
- **Processing model**: Async background workers for parsing, transcription, enrichment, indexing

## Key Components

| Component | Purpose |
|---|---|
| MCP server | Exposes tools and resources to AI clients |
| Ingest service | Accepts content from files, URLs, notes, feeds, email, calendar |
| Background workers | Async parsing, transcription, enrichment, indexing |
| Query service | Hybrid retrieval, reranking, source-backed answers |
| Relationship service | Entities, typed links, document connections |

## Processing Pipeline

Source item → Acquire → Normalize → Chunk → Embed → Summarize → Extract entities → Extract relationships → Index/Store → Queryable

## Phase Plan

1. Core document/note/URL ingestion, summaries, hybrid retrieval
2. Entity extraction, typed document links, relationship-aware retrieval
3. RSS, email, calendar ingestion
4. Dedicated graph UX and richer exploration

## Build & Dev Commands

| Task | Command |
|---|---|
| Install dependencies | `uv sync` |
| Run tests | `uv run pytest` |
| Lint | `uv run ruff check src/ tests/` |
| Format | `uv run ruff format src/ tests/` |
| Start database | `docker compose up -d` |
| Stop database | `docker compose down` |
| New migration | `uv run alembic revision --autogenerate -m "description"` |
| Apply migrations | `uv run alembic upgrade head` |
| Run CLI | `uv run hermione` |
| Run MCP server | `uv run hermione-mcp` |

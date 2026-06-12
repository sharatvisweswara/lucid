# Hybrid Search Relevance — Fix Plan (Medium)

## Context

Hermione's search feels noisy because the current hybrid path accepts weak
nearest-neighbor matches and silently mixes related documents into the ranked
result list. The fix keeps search simple: direct evidence first, related
exploration elsewhere.

## Scope

**In:** retrieval ranking, full-text matching over chunk/title/section text,
additive full-text indexes, focused backend tests.

**Out:** separate search service, Elasticsearch, vector database migration, LLM
reranking, UI redesign, and eval corpus construction.

## Architecture

```text
API / MCP / CLI
      |
      v
query.service.search/search_chunks
      |
      +--> embed_query --> pgvector candidate query
      |
      +--> Postgres FTS candidate query
      |
      v
threshold weak evidence -> weighted RRF -> document/chunk results
```

```text
User/API        Query service        Postgres
   |                 |                  |
   |-- search(q) --->|                  |
   |                 |-- vector(q) ---->|
   |                 |<-- candidates ---|
   |                 |-- full-text(q) ->|
   |                 |<-- candidates ---|
   |                 |-- fuse/filter ---|
   |<-- direct docs--|                  |
```

## Phases

Phase 1: relevance fix.

- Goal: make existing search stricter without adding a new subsystem.
- Steps: add tests, implement ranking evidence and thresholds, add full-text index metadata/migration, run tests.
- Files modified: query service, knowledge model, one migration, query tests.
- Tests added: direct search default, weak vector rejection, title-only lexical search.
- Rollback: revert the phase commit and downgrade the additive index migration.

## TDD plan

Write the query-service tests first and confirm they fail against the current
implementation. Then implement the minimum ranking and schema changes needed to
make them pass, followed by the full test suite.

## Verification criteria

- New query-service tests pass.
- Existing API smoke test for `/api/search` and `/api/answer` still passes.
- Full `task test` passes or any environment blocker is reported with the exact failure.

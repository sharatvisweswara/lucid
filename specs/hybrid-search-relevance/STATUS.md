# Hybrid Search Relevance — Status

## TL;DR

The existing hybrid search path is stricter and simpler. Direct search now returns
direct matches by default, rejects weak vector-only neighbors, and considers
document titles and chunk section paths as full-text evidence.

## Phase status

| Phase | What | Tests added | Status |
|---|---|---:|---|
| 1 | Relevance fix | 4 | Complete |

## Verification

- `uv run pytest tests/test_query_service.py`: 4 passed.
- `uv run ruff check ...changed files...`: passed.
- `uv run alembic heads`: `5d7b8e9c1a2f (head)`.
- `task test`: 253 passed.

## Architecture

```text
API / MCP / CLI
      |
      v
query.service.search/search_chunks
      |
      +--> embed_query --> pgvector candidates filtered by distance
      |
      +--> Postgres FTS over title/section/content
      |
      v
evidence-weighted RRF -> direct document/chunk results
```

## Not done

- Eval corpus tuning. The ranking constants are visible in
  `src/hermione/query/service.py` and should be adjusted once real queries are
  available.

## Review note

No subagents were spawned. The available subagent tool requires the user to
explicitly request delegation, so this change used local review plus tests.

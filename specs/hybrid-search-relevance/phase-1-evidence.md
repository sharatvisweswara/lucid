# Phase 1 — Hard Evidence

## Red test run

Command:

```bash
uv run pytest tests/test_query_service.py
```

Observed before implementation: 3 failed, 1 passed. Failures showed default
related-document expansion, weak vector-only results surviving, and blank queries
calling pgvector.

## Focused tests

Command:

```bash
uv run pytest tests/test_query_service.py
```

Observed after implementation: 4 passed in 0.74s.

## Lint on changed files

Command:

```bash
uv run ruff check src/hermione/query/service.py src/hermione/models/knowledge.py tests/test_query_service.py migrations/versions/5d7b8e9c1a2f_search_relevance_fts_indexes.py
```

Observed: All checks passed.

Note: full-repo ruff still reports unrelated pre-existing issues in stream,
GitHub, LLM, and older test files.

## Migration check

Command:

```bash
uv run alembic heads
```

Observed: `5d7b8e9c1a2f (head)`.

## Full suite

Command:

```bash
task test
```

Observed: 253 passed in 27.23s.

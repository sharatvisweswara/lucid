# Phase 1 — Verification Plan

## Pre-flight

| Check | Command | Pass criteria |
|---|---|---|
| New tests fail before implementation | `uv run pytest tests/test_query_service.py` | Failures show current noisy search behavior. |

## Post-implementation

| Check | Command | Pass criteria |
|---|---|---|
| Focused query tests | `uv run pytest tests/test_query_service.py` | 4 passed. |
| Changed-file lint | `uv run ruff check src/hermione/query/service.py src/hermione/models/knowledge.py tests/test_query_service.py migrations/versions/5d7b8e9c1a2f_search_relevance_fts_indexes.py` | Exit 0. |
| Migration head check | `uv run alembic heads` | Single head is `5d7b8e9c1a2f`. |
| Full suite | `task test` | 253 passed. |

# Phase 0 — Evidence

## What was built

Schema, config, and worker wiring for the personal-streams feature.

## Files changed

| File | Change |
|---|---|
| `src/hermione/models/knowledge.py` | Added `StreamKind` enum, `Stream` model, `stream_id`/`external_id` columns on `Document`, partial unique index `uq_documents_stream_external` |
| `src/hermione/config.py` | Added `stream_*` and `imap_*` config fields |
| `src/hermione/workers/__init__.py` | Added `import_paths` for streams worker module; `worker_defaults={"delete_jobs": "always"}` |
| `src/hermione/cli/app.py` | `db:seed` includes `rss` and `email` sources |
| `src/hermione/ingest/service.py` | Fixed return type annotation: `-> tuple[uuid.UUID, DocumentStatus]` |
| `src/hermione/db.py` | Changed `async_session` from `async_sessionmaker` instance to a function delegating to patchable `_factory` — fixes test isolation |
| `migrations/versions/38f526b74f99_personal_streams_schema.py` | Alembic migration: creates `streams` table, adds `stream_id`/`external_id` to `documents` |
| `tests/conftest.py` | Updated conftest to patch `db_mod._factory` (not `db_mod.async_session`) |
| `tests/test_stream_models.py` | 7 tests covering stream creation, uniqueness, document dedup index, FK cascade |

## Test run

```
uv run pytest tests/ -v
52 passed in 11.46s
```

All 7 stream model tests pass. Zero regressions across the full 52-test suite.

## Migration applied

```
task migrate
# INFO  [alembic.runtime.migration] Running upgrade d9e2b4f1c6a3 -> 38f526b74f99, personal streams schema
```

## DB schema verified

- `streams` table created with `uq_streams_kind_url` constraint
- `documents.stream_id` FK with `ON DELETE SET NULL`
- `documents.external_id` text column, nullable
- Partial unique index `uq_documents_stream_external (stream_id, external_id) WHERE stream_id IS NOT NULL`

## Notable fix

`hermione.db.async_session` was an `async_sessionmaker` instance. Conftest patched `db_mod.async_session`
with a new object, but test files that did `from hermione.db import async_session` at module level
retained a binding to the original (main DB) session factory. Tests were writing to the main DB.

Fixed by changing `async_session` to a function that reads module-level `_factory` at call time.
Conftest now patches `_factory`; since the function's `__globals__` is `hermione.db.__dict__`, all
existing `from hermione.db import async_session` imports automatically pick up the test factory.

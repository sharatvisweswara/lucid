# Phase 0 — DB migration + config

## Goal
Establish the schema foundation (streams table, document dedup columns) and config additions.
No business logic. Everything downstream depends on this being correct.

## Scope
**In:**
- New `streams` table with `UNIQUE(kind, url)`
- `stream_id` (FK → streams, ON DELETE SET NULL) and `external_id` on `documents`
- Partial unique index on documents: WHERE stream_id IS NOT NULL
- `Stream` SQLAlchemy model
- Config additions for stream defaults
- Fix `ingest_and_process` return type annotation (`-> uuid.UUID` → `-> tuple[uuid.UUID, DocumentStatus]`)
- Update `db_seed` to include rss/email sources
- `worker_defaults={"delete_jobs": "always"}` on procrastinate App

**Out:** No business logic, no acquire adapters, no CLI commands beyond db_seed.

## Files to be modified (exhaustive)
- `migrations/versions/<hash>_personal_streams_schema.py` — new migration
- `src/hermione/models/knowledge.py` — Stream model, Document stream_id/external_id columns
- `src/hermione/ingest/service.py` — fix return type annotation only
- `src/hermione/config.py` — stream config fields
- `src/hermione/cli/app.py` — db_seed sources list
- `src/hermione/workers/__init__.py` — worker_defaults

## Tests to be added
- `tests/test_stream_models.py`:
  - `test_stream_create` — create Stream row, read back
  - `test_stream_unique_kind_url` — duplicate (kind, url) raises IntegrityError
  - `test_document_stream_columns_nullable` — existing document creation still works (stream_id=None)
  - `test_document_dedup_index` — two docs with same stream_id+external_id raises IntegrityError
  - `test_document_dedup_allows_null_stream_id` — two docs with stream_id=None don't conflict
  - `test_stream_delete_nullifies_document_stream_id` — delete stream → document.stream_id becomes NULL

## Verification criteria
- [ ] All new tests pass (RED → GREEN)
- [ ] Existing tests pass (zero regressions)
- [ ] `task migrate` runs clean on a fresh DB
- [ ] `alembic downgrade -1` then `alembic upgrade head` succeeds

## Rollback
| Action | Time | Data risk |
|---|---|---|
| `alembic downgrade -1` | <1 min | Drops streams table and document columns; no data loss if no stream rows exist |
| Revert code changes | <2 min | None |

All later phases must be rolled back first.

# Phase 0 — DB migration + model

## Goal

Add the `intelligence_sessions` table to Postgres and the `IntelligenceSession`
SQLAlchemy model to `knowledge.py`.

## Scope

**In:**
- New Alembic migration `migrations/versions/c7f2d9e1a4b8_intelligence_sessions.py`
- `IntelligenceSession` model class in `src/hermione/models/knowledge.py`

**Out (explicitly):**
- Service layer (Phase 1)
- API routes (Phase 2)
- Any frontend changes

## Files to be modified (exhaustive)

- `migrations/versions/c7f2d9e1a4b8_intelligence_sessions.py` (new) — creates
  `intelligence_sessions` table with id, mode, query, preview, created_at,
  updated_at columns; UNIQUE constraint on (mode, query); index on updated_at DESC
- `src/hermione/models/knowledge.py` — add `IntelligenceSession` mapped class

## Schema

- `id UUID PRIMARY KEY DEFAULT gen_random_uuid()`
- `mode VARCHAR(16) NOT NULL` with `CHECK (mode IN ('ask', 'search', 'chat'))`
- `query TEXT NOT NULL`
- `preview TEXT NOT NULL DEFAULT ''`
- `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`
- `updated_at TIMESTAMPTZ NOT NULL DEFAULT now()`
- `UNIQUE (mode, query)` — backed by a unique index; conflict target for the upsert
- Index on `updated_at DESC` — for the list_recent() ORDER BY

## Tests to be added

- `tests/test_intelligence.py::test_model_exists` — smoke test that imports the
  model, checks `__tablename__ == "intelligence_sessions"`, and verifies all
  column names are present in `IntelligenceSession.__table__.columns`

## Verification criteria

- [ ] All new tests pass (RED → GREEN)
- [ ] Existing tests pass (zero regressions)
- [ ] `Base.metadata.tables` contains `"intelligence_sessions"`
- [ ] Model round-trips via the test DB: insert a row, select it back

## Rollback

| Action | Time | Data risk |
|---|---|---|
| Revert model change + delete migration file | 2 min | None — purely additive |
| `alembic downgrade -1` on a live DB | 1 min | Drops the new table only |

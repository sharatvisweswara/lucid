# Phase 0 — Summary

## Status: ✅ COMPLETE

## What was built
- `IntelligenceSession` SQLAlchemy model in `src/hermione/models/knowledge.py` with
  id, mode, query, preview, created_at, updated_at columns plus a unique constraint
  on (mode, query) and an index on updated_at
- Alembic migration `c7f2d9e1a4b8_intelligence_sessions.py` (additive, safe to downgrade)
- `tests/test_intelligence.py` with Phase 0 test (smoke import + column verification)

## Tests
| Category | Count | Status |
|---|---|---|
| New unit tests | 1 | ✅ |
| Existing tests | 219 | ✅ no regressions |

**Total new tests: 1. Zero regressions.**

## Deviations from plan
None.

## Honest weaknesses
1. The `updated_at` index is on `updated_at ASC` at the ORM level; the migration
   creates it `DESC` explicitly via `sa.text("updated_at DESC")`. If Alembic
   autogenerate is run in the future it may flag this as a drift. Acceptable
   for now — the query planner will use it in both directions.
2. The CHECK constraint on `mode` is not enforced at the ORM layer; it only fires
   at the DB level. A wrong `mode` string passed in Python won't fail until the
   DB insert. Mitigated by the service layer in Phase 1 which only calls this
   with literal strings.

## Risks deferred to Phase 1
- Service layer (record_session, list_recent) — implemented in Phase 1
- Any query normalization — Phase 1

## Next phase entry criteria
- [x] 1 new test passes
- [x] 219 existing tests pass (zero regressions)
- [x] Phase 0 committed

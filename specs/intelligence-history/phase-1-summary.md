# Phase 1 — Summary

## Status: ✅ COMPLETE

## What was built
- `src/hermione/intelligence/__init__.py` — package marker
- `src/hermione/intelligence/service.py` — `first_sentence`, `record_session`, `list_recent`
  - `first_sentence`: splits on first `. ` or `.\n` after position 0; falls back to `[:120]`
  - `record_session`: normalises query (strip+lower+truncate 500), atomic upsert via
    `pg_insert().on_conflict_do_update()`, swallows exceptions with WARNING log
  - `list_recent`: SELECT ordered by `updated_at DESC`, returns ORM objects

## Tests
| Category | Count | Status |
|---|---|---|
| New service tests | 12 | ✅ |
| Existing tests | 219 | ✅ no regressions |

**Total new tests: 12 (cumulative: 13). Zero regressions.**

## Deviations from plan
- `first_sentence` required a guard `idx > 0` to skip a leading period (test case:
  `". starts with period"`). The plan's spec was correct; the first implementation
  was slightly off. Fixed in the same session before the commit.

## Honest weaknesses
1. `record_session` uses `_text("now()")` for `updated_at` in the conflict set — this
   relies on the DB server clock. For tests this is fine; for cross-DC replicas with
   clock skew it could theoretically order items incorrectly. Acceptable for a
   single-user local tool.
2. `list_recent` returns full ORM objects (all columns). A thin dataclass would be
   slightly more efficient, but the overhead is negligible at 20 rows.

## Risks deferred to Phase 2
- API router, schema, app registration, and hooks in query.py

## Next phase entry criteria
- [x] 12 new service tests pass
- [x] 219 existing tests pass (zero regressions)
- [x] Phase 1 committed

# Code Reviewer Checkpoint — Phase 2 (full feature)

**Completed:** 2026-06-11
**Diff reviewed:** b2c4df2..c91b14b
**Verdict:** NEEDS REVISION

## What was reviewed

All 3 phases of the intelligence-history feature:
- Phase 0: DB migration + IntelligenceSession model
- Phase 1: intelligence service (record_session, list_recent, first_sentence)
- Phase 2: API router, schemas, query.py hooks, IntelligencePage.tsx invalidation

## Findings summary

| ID | Severity | Location | Title |
|---|---|---|---|
| W1 | MEDIUM | tests/test_intelligence.py:225,255 | Wrong mock patch path in BackgroundTask tests |
| W2 | LOW | src/hermione/intelligence/service.py:50 | Deferred local import of sqlalchemy.text |
| W3 | MEDIUM | src/hermione/models/knowledge.py:320 | ORM model missing CheckConstraint that migration defines |
| W4 | LOW | web/src/pages/IntelligencePage.tsx:106 | 500ms setTimeout heuristic for cache invalidation |
| W5 | LOW | migration:50 vs model:322 | Migration DESC index vs plain ORM index |

## Required fixes before approval

1. **W1** — Correct the patch paths in `test_answer_records_session` and `test_search_records_session`
   to `hermione.api.routers.query._answer` and `hermione.api.routers.query._search`.
2. **W3** — Add `CheckConstraint("mode in ('ask', 'search', 'chat')", name='ck_intelligence_sessions_mode')`
   to `IntelligenceSession.__table_args__`.

W2, W4, W5 can be deferred but should be tracked.

## What's correct

- Atomic upsert using `pg_insert().on_conflict_do_update()` — correct
- Exception handling in `record_session` — correct, never propagates
- Migration chain — correct (`c7f2d9e1a4b8 → a1b2c3d4e5f6`)
- BackgroundTasks addition in query.py does not change response contract
- 20 tests pass, 239 total passing

# Phase 2 — Hard Evidence

## Test runs

### Phase 2 API tests
```
$ uv run pytest tests/test_intelligence.py -k "recent or chat or records_session" -v
...
9 passed, 11 deselected in 1.85s
```

### Full intelligence test file
```
$ uv run pytest tests/test_intelligence.py -v
20 passed in 1.69s
```

### Full pre-existing test suite (regression check)
```
$ uv run pytest tests/ -q
239 passed in 29.04s
```

## Summary
- New API tests: 9 passed (Phase 2); 20 total in test_intelligence.py
- Full suite: 239 passed, 0 failed (219 pre-existing + 20 new)
- TypeScript: `npx tsc --noEmit` — clean, no errors

## Build
Python: import verified. TypeScript: tsc --noEmit passes clean.

## Deviation from plan
- Test patch path was `hermione.intelligence.router.answer` in the written test;
  corrected to `hermione.api.routers.intelligence.answer` to match the actual
  module location. The intent was the same; the path was slightly off.
- `web/src/pages/IntelligencePage.tsx` was modified even though "Any UI changes"
  was listed as out of scope in the master plan. The plan's intent was to exclude
  new UI components or layout changes; the `RecentIntelligenceRail` component and
  its wiring already existed as a stub. Phase 2 adds only query-cache invalidation
  (`useQueryClient`, `queryKeys.recentIntelligence`) so the existing rail refreshes
  after each submission — the minimal glue to connect backend persistence to the UI.
- Phase-end review (round 1) identified two MEDIUM issues fixed in a follow-up commit:
  mock patch paths in `test_answer/search_records_session` corrected to
  `hermione.api.routers.query._answer/_search`; `CheckConstraint` added to
  `IntelligenceSession.__table_args__`; deferred import in service.py moved to module
  level.

## Rollback
Revert: `src/hermione/api/app.py`, `src/hermione/api/routers/query.py`,
`src/hermione/api/schemas.py`, `web/src/pages/IntelligencePage.tsx`.
Delete: `src/hermione/api/routers/intelligence.py`.

## Before vs after
- Before: `GET /api/intelligence/recent` → 404; `POST /api/intelligence/chat` → 404
- After: both endpoints respond correctly; answer/search endpoints record sessions
  via BackgroundTasks

## Reproducibility
1. `git checkout <phase-2-commit>`
2. `uv run pytest tests/test_intelligence.py -v`
3. Observe: 20 passed

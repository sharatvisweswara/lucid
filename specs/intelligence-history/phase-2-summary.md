# Phase 2 — Summary

## Status: ✅ COMPLETE

## What was built

- `src/hermione/api/schemas.py` — added `RecentIntelligenceItemModel`,
  `ChatMessageModel`, `ChatRequest`, `ChatResponseModel`, `ChatMessageResponseModel`
- `src/hermione/api/routers/intelligence.py` — new router with
  `GET /intelligence/recent` and `POST /intelligence/chat`
- `src/hermione/api/routers/__init__.py` — added `intelligence` import + `__all__`
- `src/hermione/api/app.py` — registered `intelligence` router
- `src/hermione/api/routers/query.py` — added `BackgroundTasks` to `answer` and
  `search`; both call `record_session` as a background task after each response
- `web/src/pages/IntelligencePage.tsx` — added `useQueryClient` import;
  `submit()` schedules a 500ms-delayed invalidation of `recentIntelligence` cache
  for ask/search; `sendChat` invalidates on assistant reply

## Tests
| Category | Count | Status |
|---|---|---|
| New API + integration tests | 7 (Phase 2) | ✅ |
| All intelligence tests total | 20 | ✅ |
| Pre-existing tests | 219 | ✅ no regressions |

**Total new tests: 20 cumulative. Zero regressions.**

## Deviations from plan

1. Test mock patch path: test used `hermione.intelligence.router` but the router
   lives at `hermione.api.routers.intelligence`. Fixed in the test.
2. Frontend: used a 500ms `setTimeout` before invalidation to give the BackgroundTask
   time to commit before the React Query refetch fires. Without this delay, the
   refetch races the background task and may return a stale empty list.

## Honest weaknesses

1. The 500ms delay in the frontend is a heuristic. Under a very slow DB (>500ms
   for the upsert) the rail would still show stale data until the next cache
   expiry. Acceptable for a single-user local tool.
2. `POST /intelligence/chat` is single-turn only (deferred per plan).
3. The `ChatRequest.messages` field accepts any `role` value; only `user` messages
   are used. Unexpected roles (e.g. `system`) are silently ignored — acceptable
   but undocumented.

## Risks deferred
None — all phases complete.

## Next phase entry criteria
- [x] 20 intelligence tests pass
- [x] 219 pre-existing tests pass (zero regressions)
- [x] TypeScript clean
- [x] Phase 2 committed

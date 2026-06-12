# intelligence-history — Status

**TL;DR:** Phase 1 of the Intelligence page plan is complete. The backend now persists
sessions after every Ask/Search/Chat query; `GET /api/intelligence/recent` returns the 20
most-recent sessions; the existing `RecentIntelligenceRail` component is wired to
invalidate its cache after each submission. All 20 new tests pass, zero regressions.

## Phase status

| Phase | What | Tests added | Commit | Status |
|---|---|---|---|---|
| 0 | intelligence_sessions table + model | +1 | a3db8ec | ✅ |
| 1 | record_session / list_recent service | +12 | e9bc75b | ✅ |
| 2 | API router + schema + app wiring + query hooks | +7 | c91b14b | ✅ |
| — | Phase-end review fixes | 0 | 7070fb2 | ✅ |
| — | ORM index direction fix | 0 | 1daa7c4 | ✅ |

**Total new tests: 20. Passing tests: 239 (219 + 20). Regressions: 0.**

## Test counts across phases

```
Pre-feature baseline:   219 passing
After Phase 0:          220 passing (+1)
After Phase 1:          232 passing (+12)
After Phase 2:          239 passing (+7)
Final (post-fixes):     239 passing (+0)
```

## Architecture

```
Browser
  │
  ├─ GET /api/intelligence/recent
  │       └─ intelligence.service.list_recent()
  │               └─ SELECT * FROM intelligence_sessions ORDER BY updated_at DESC LIMIT 20
  │
  ├─ POST /api/intelligence/chat  {messages, source_type?}
  │       ├─ validate: filter role=="user"; 422 if none
  │       ├─ query.service.answer(last_user_msg)
  │       ├─ return ChatResponseModel
  │       └─ BackgroundTask: record_session("chat", msg, preview)
  │
  ├─ POST /api/answer  (existing)
  │       ├─ query.service.answer()
  │       └─ BackgroundTask: record_session("ask", question, preview)
  │
  └─ POST /api/search  (existing)
          ├─ query.service.search()
          └─ BackgroundTask: record_session("search", query, preview)

record_session: INSERT ... ON CONFLICT (mode, query) DO UPDATE SET preview, updated_at
```

## Files modified/created

| File | Change |
|---|---|
| `migrations/versions/c7f2d9e1a4b8_*` | New migration — intelligence_sessions table |
| `src/hermione/models/knowledge.py` | IntelligenceSession model |
| `src/hermione/intelligence/__init__.py` | New package |
| `src/hermione/intelligence/service.py` | record_session, list_recent, first_sentence |
| `src/hermione/api/schemas.py` | 5 new Pydantic models |
| `src/hermione/api/routers/intelligence.py` | New router (2 endpoints) |
| `src/hermione/api/routers/__init__.py` | intelligence added |
| `src/hermione/api/app.py` | intelligence registered |
| `src/hermione/api/routers/query.py` | BackgroundTasks + session recording |
| `web/src/pages/IntelligencePage.tsx` | Cache invalidation after submit |
| `tests/test_intelligence.py` | 20 new tests |

## What's NOT done (follow-ups from the plan)

- Phase 2: Richer search result cards (score badges, latency, pagination)
- Phase 3: Synthesized report view
- Multi-turn chat context (single-turn only today)
- Session expiry / history deletion

## Honest assessment

**Strengths:**
- Atomic upsert prevents phantom duplicates from rapid double-submit or concurrent requests
- Exception handling in record_session is correct — failures are logged and never
  propagate to the caller (BackgroundTask environment)
- Test coverage is complete: insert, upsert, case-dedup, ordering, limit, error-swallow,
  first_sentence edge cases, all API paths

**Weaknesses:**
- 500ms `setTimeout` for cache invalidation is a heuristic; on a very slow DB the
  rail may still show stale data until the next cache expiry
- Chat endpoint is single-turn only (known; documented)
- `first_sentence` splits on `. ` only, not `!\s` or `?\s` — preview text from
  exclamations won't be trimmed to a sentence

Net: ready for production use on the single-user local tool.

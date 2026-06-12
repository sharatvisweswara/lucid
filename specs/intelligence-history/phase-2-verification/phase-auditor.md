# Phase 2 — Auditor Verdict (all 3 phases combined)

## Verdict: NEEDS_REVISION

One scope-creep item landed without acknowledgement in evidence.md. All
promised functionality was delivered and all tests pass.

---

## Scope contract

### Phase 0

| Promised file | Modified? | Notes |
|---|---|---|
| `migrations/versions/c7f2d9e1a4b8_intelligence_sessions.py` | yes | correct hex prefix; all columns present; CHECK and UNIQUE constraints present |
| `src/hermione/models/knowledge.py` | yes | `IntelligenceSession` model added at line 308 |
| (out of scope) any existing table | not touched | no regressions |

### Phase 1

| Promised file | Modified? | Notes |
|---|---|---|
| `src/hermione/intelligence/__init__.py` | yes | new file, present in diff |
| `src/hermione/intelligence/service.py` | yes | `record_session`, `list_recent`, `first_sentence` all present |

Implementation specifics verified:
- `pg_insert().on_conflict_do_update(index_elements=["mode","query"])` — present (service.py:56-69)
- Query normalisation `strip().lower()[:500]` — present (service.py:52)
- Exception swallowed with `log.warning(...)` — present (service.py:73-74)

### Phase 2

| Promised file | Modified? | Notes |
|---|---|---|
| `src/hermione/api/schemas.py` | yes | all 5 schemas present at lines 77-113 |
| `src/hermione/api/routers/intelligence.py` | yes | new file; both endpoints present |
| `src/hermione/api/routers/__init__.py` | yes | `intelligence` added to imports and `__all__` |
| `src/hermione/api/app.py` | yes | `intelligence` added to router loop at line 75 |
| `src/hermione/api/routers/query.py` | yes | `BackgroundTasks` added; `record_session` called in both `answer` and `search` |
| (scope creep) `web/src/pages/IntelligencePage.tsx` | yes | MEDIUM — spec explicitly excludes "Any UI changes"; `RecentIntelligenceRail` wired in, layout restructured, `chunk` search param removed |

Out-of-scope items from spec:
- Multi-turn chat context: not present (chat is single-turn RAG as required)
- History deletion/search/filtering endpoints: not present
- MCP server changes: not present

---

## Test contract

### Phase 0

| Promised test | Present? | Layer | Passing? |
|---|---|---|---|
| `test_model_exists` | yes | unit | yes (verified by live run) |

### Phase 1

| Promised test | Present? | Layer | Passing? |
|---|---|---|---|
| `test_record_session_insert` | yes | integration | yes |
| `test_record_session_upsert` | yes | integration | yes |
| `test_record_session_case_insensitive_dedup` | yes | integration | yes |
| `test_list_recent_ordering` | yes | integration | yes |
| `test_list_recent_limit` | yes | integration | yes |
| `test_record_session_db_error` | yes | unit | yes |
| `test_first_sentence` (parametrized, 6 cases) | yes | unit | yes |

### Phase 2

| Promised test | Present? | Layer | Passing? |
|---|---|---|---|
| `test_get_recent_empty` | yes | integration/ASGI | yes |
| `test_get_recent_returns_sessions` | yes | integration/ASGI | yes |
| `test_post_chat_returns_message` | yes | integration/ASGI | yes |
| `test_post_chat_empty_messages` | yes | integration/ASGI | yes |
| `test_post_chat_no_user_message` | yes | integration/ASGI | yes |
| `test_answer_records_session` | yes | integration/ASGI | yes |
| `test_search_records_session` | yes | integration/ASGI | yes |

Test discipline:
- phase-2-evidence.md test run output present: YES (with counts and individual test names in phase-1-evidence.md; phase-2 shows counts)
- Full pre-existing suite output present: YES — "239 passed in 29.04s"
- Numbers match live re-run: YES — live run confirmed 20/20 intelligence tests pass; 239 total pass

---

## Verification criteria

| Spec criterion | Evidence | Match? |
|---|---|---|
| All new tests pass | 20/20 in test_intelligence.py; confirmed by live run | yes |
| Zero regressions in pre-existing suite | 239 passed (219 pre-existing + 20 new) | yes |
| `GET /api/intelligence/recent` returns `[]` on empty DB | `test_get_recent_empty` passes | yes |
| After `POST /api/answer`, row in `intelligence_sessions` with `mode="ask"` | `test_answer_records_session` passes | yes |
| After `POST /api/search`, row with `mode="search"` | `test_search_records_session` passes | yes |
| `POST /api/intelligence/chat` returns message with `role="assistant"` | `test_post_chat_returns_message` passes | yes |
| Re-running same query updates `updated_at`, not new row | `test_record_session_upsert` passes | yes |

---

## Rollback safety

Phase 0: drop migration file + revert model change — purely additive; documented correctly.
Phase 1: delete `src/hermione/intelligence/` — no DB changes; documented correctly.
Phase 2: revert `app.py`, `query.py`, `schemas.py`; delete `intelligence.py` router — documented correctly.

The UI change (`web/src/pages/IntelligencePage.tsx`) is not mentioned in the rollback section. If Phase 2 is rolled back at the API layer, the UI will reference a non-existent endpoint (`/api/intelligence/recent`) and import a component (`RecentIntelligenceRail`) that still calls it. The rollback path as documented is incomplete for the actual delivered changeset.

---

## Findings

### CRITICAL

None.

### HIGH

None.

### MEDIUM

**M1 — Scope creep: `web/src/pages/IntelligencePage.tsx` modified (172 diff lines)**

File: `web/src/pages/IntelligencePage.tsx`

The spec's "Out of scope (explicitly)" list includes "Any UI changes." This file was modified to add `RecentIntelligenceRail`, hook up `queryKeys.recentIntelligence` cache invalidation, remove the `chunk` search parameter, and restructure the main layout. The evidence file does not acknowledge this deviation.

This is not a delivery failure — the UI change logically pairs with the `GET /api/intelligence/recent` endpoint — but it violates the stated scope boundary and the rollback docs are incomplete because of it.

To unblock approval: add a note to `phase-2-evidence.md` under "Deviation from plan" acknowledging the UI changes, and update the rollback section to include reverting `web/src/pages/IntelligencePage.tsx`.

---

## Recommendation

Add a "Deviation from plan" entry in `phase-2-evidence.md` noting that `web/src/pages/IntelligencePage.tsx` was modified to wire in the history rail, and extend the rollback docs to cover that file. Once acknowledged, this is approvable — all promised functionality is delivered, all 20 tests pass (20/20 live-verified), and 239-test full suite is clean.

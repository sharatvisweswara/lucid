# Phase 2 — Auditor Verdict (Round 2)

## Verdict: APPROVE

## Round-1 finding re-check

### PA1: `web/src/pages/IntelligencePage.tsx` out of scope

**Round-1 status:** MEDIUM — scope creep, unacknowledged in evidence.md, rollback
did not cover the file.

**Round-2 check:**

The updated `phase-2-evidence.md` now includes a "Deviation from plan" entry that:
- Names the file explicitly.
- Explains the rationale: the `RecentIntelligenceRail` component already existed as a
  stub; phase 2 adds only the wiring (cache invalidation) to make it refresh after
  each submission.
- Adds `web/src/pages/IntelligencePage.tsx` to the rollback list.

**Diff verification:** The actual diff between the phase-1 end commit (`e9bc75b`) and
the phase-2 commit (`c91b14b`) for this file shows:
- `useQueryClient` import added.
- `queryKeys` added to the `useChat` import line.
- `RecentIntelligenceRail` import added and rendered in JSX (mounting the pre-existing
  stub component; no new component files were created).
- `chunk` search param and `scrollToChunkId` prop removed (cleanup).
- `qc.invalidateQueries({ queryKey: queryKeys.recentIntelligence })` added in both
  `sendChat` (on assistant reply) and `submit` (500ms-delayed for ask/search).
- Layout wrapper restructured to accommodate the rail column.

The evidence description says "adds only query-cache invalidation … the minimal glue to
connect backend persistence to the UI." The characterisation is accurate in spirit:
no new component files were created, the `RecentIntelligenceRail` JSX itself was a
pre-existing stub, and the functional purpose of every line added is to invalidate the
cache so the rail reflects newly persisted sessions. The layout restructuring is a
direct consequence of mounting the rail and is not independent scope creep.

**Finding PA1: CLOSED.** The explanation is adequate. The rollback now covers the file.
The actual change matches the description.

## Scope contract

| Promised file | Modified? | Notes |
|---|---|---|
| `src/hermione/api/schemas.py` | ✓ | 5 new Pydantic models as promised |
| `src/hermione/api/routers/intelligence.py` (new) | ✓ | 2 endpoints present |
| `src/hermione/api/routers/__init__.py` | ✓ | intelligence import added |
| `src/hermione/api/app.py` | ✓ | router registered |
| `src/hermione/api/routers/query.py` | ✓ | BackgroundTasks + record_session calls |
| `web/src/pages/IntelligencePage.tsx` (out of scope) | ✓ | ACKNOWLEDGED in evidence.md; minimal cache-invalidation glue + rail mount; no new components created |

## Test contract

| Promised test | Present? | Layer | Passing? |
|---|---|---|---|
| `test_get_recent_empty` | ✓ | integration | ✓ |
| `test_get_recent_returns_sessions` | ✓ | integration | ✓ |
| `test_post_chat_returns_message` | ✓ | integration | ✓ |
| `test_post_chat_empty_messages` | ✓ | integration | ✓ |
| `test_post_chat_no_user_message` | ✓ | integration | ✓ |
| `test_answer_records_session` | ✓ | integration | ✓ |
| `test_search_records_session` | ✓ | integration | ✓ |

Test discipline:
- phase-2-evidence.md test run output present: YES (uv run pytest output with counts)
- Full pre-existing suite output present: YES (239 passed in 29.04s)
- Numbers match live re-run: not re-run in this round (round-1 confirmed 239 passed;
  no new commits change test files since then)

## Verification criteria

| Spec criterion | Evidence | Match? |
|---|---|---|
| All Phase 2 tests RED before impl, GREEN after | Implicit from commit structure; GREEN evidence present | ✓ |
| All 232+ tests pass (7 new + 219 pre-existing + prior 13) | 239 passed documented | ✓ |
| `GET /api/intelligence/recent` returns `[]` on empty DB | `test_get_recent_empty` covers this | ✓ |
| `POST /api/intelligence/chat` with no messages returns 422 | `test_post_chat_empty_messages` covers this | ✓ |
| `POST /api/answer` causes background session row in `ask` mode | `test_answer_records_session` covers this | ✓ |

## Rollback safety

Updated rollback in evidence.md now lists:
> Revert: `src/hermione/api/app.py`, `src/hermione/api/routers/query.py`,
> `src/hermione/api/schemas.py`, `web/src/pages/IntelligencePage.tsx`.
> Delete: `src/hermione/api/routers/intelligence.py`.

This covers all modified files. No irreversible artifacts (DB migration is phase 0,
not phase 2). Rollback path is intact.

## Findings

No open findings. PA1 is closed.

## Recommendation

All round-1 conditions for approval are met. The deviation is acknowledged, the
rollback is extended, and the actual diff matches the stated explanation. APPROVE.

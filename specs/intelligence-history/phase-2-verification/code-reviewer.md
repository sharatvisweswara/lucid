# Code Review — intelligence-history (all 3 phases, full feature diff)

**Diff scope:** `b2c4df2..c91b14b`
**Verdict:** NEEDS REVISION

---

## Changes Reviewed

| File | What changed |
|---|---|
| `src/hermione/models/knowledge.py` | `IntelligenceSession` ORM model added |
| `migrations/versions/c7f2d9e1a4b8_intelligence_sessions.py` | New migration for `intelligence_sessions` table |
| `src/hermione/intelligence/__init__.py` | New package init (single docstring) |
| `src/hermione/intelligence/service.py` | `record_session`, `list_recent`, `first_sentence` |
| `src/hermione/api/schemas.py` | 4 new Pydantic models: `RecentIntelligenceItemModel`, `ChatMessageModel`, `ChatRequest`, `ChatMessageResponseModel`, `ChatResponseModel` |
| `src/hermione/api/routers/intelligence.py` | New router: `GET /intelligence/recent`, `POST /intelligence/chat` |
| `src/hermione/api/routers/__init__.py` | `intelligence` added to imports and `__all__` |
| `src/hermione/api/app.py` | `intelligence` added to router loop |
| `src/hermione/api/routers/query.py` | `BackgroundTasks` added; `record_session` called in `answer` and `search` |
| `web/src/pages/IntelligencePage.tsx` | `useQueryClient` + cache invalidation on submit and chat success |
| `tests/test_intelligence.py` | 20 new tests across all three phases |

## Context Checked

- `tests/conftest.py` — test DB setup, auto-truncate between tests
- `src/hermione/query/service.py` — `AnswerResult`, `DocumentSource`, `answer()` implementation
- `src/hermione/api/routers/` (all existing routers) — pattern baseline
- `web/src/data/hooks.ts` — `queryKeys.recentIntelligence` definition

---

## Test Assessment

- Tests present: Yes
- Test quality: Adequate, with one structural flaw (see CR1)
- Coverage gaps: `test_answer_records_session` / `test_search_records_session` assert correct
  behavior but the mocks they set up do not actually intercept the calls (see CR1)
- TDD compliance: Tests appear to be written first; evidence file documents RED→GREEN flow

---

## Critical Issues

None that would cause a production incident. The code is correct; the issues below are
test-quality and minor divergence-from-spec items.

---

## Warnings (should fix)

### W1 — Wrong mock patch path in `test_answer_records_session` and `test_search_records_session`

**Location:** `tests/test_intelligence.py:225`, `tests/test_intelligence.py:255`

`test_answer_records_session` patches `hermione.query.service.answer`. But `query.py` imports
it as `from hermione.query.service import answer as _answer`, which creates a local binding at
import time. Patching the source module name does not affect the already-bound name `_answer`
inside `query.py`. The mock is never called.

The test passes because the test DB is empty: `search_chunks()` returns `[]`, so `answer()`
returns early with `"No relevant content found in the knowledge base."` — no LLM call, no crash.
`record_session` then runs and writes a row, satisfying the assertion. The test is accidentally
correct, not intentionally correct.

The correct patch path is `hermione.api.routers.query._answer`. Same analysis applies to
`test_search_records_session` patching `hermione.query.service.search` vs the bound
`hermione.api.routers.query._search`.

**Fix:** Change the patch targets:
```python
patch("hermione.api.routers.query._answer", new_callable=AsyncMock) as mock_answer
patch("hermione.api.routers.query._search", new_callable=AsyncMock) as mock_search
```

### W2 — `_text` imported inside function body for no reason

**Location:** `src/hermione/intelligence/service.py:50`

`from sqlalchemy import text as _text` is a deferred local import inside `record_session`.
The module top already has `from sqlalchemy import select` so this is not avoiding a circular
import. It should be a top-level import like every other sqlalchemy symbol in this file.

### W3 — `IntelligenceSession` ORM model omits `CheckConstraint` that the migration defines

**Location:** `src/hermione/models/knowledge.py:320`

The migration at line 46 adds:
```sql
CHECK (mode IN ('ask', 'search', 'chat'))
```
The ORM `__table_args__` on `IntelligenceSession` has no corresponding `CheckConstraint`.
This is inconsistent: `Base.metadata.create_all` (used by the test suite's `conftest.py`) will
create the table without the constraint. Any test that tries to insert an invalid mode value
via the ORM will succeed silently. It also means future `alembic autogenerate` runs will emit
a spurious "detected removed check constraint" diff.

Add to `__table_args__`:
```python
CheckConstraint("mode in ('ask', 'search', 'chat')", name="ck_intelligence_sessions_mode"),
```
`CheckConstraint` is already imported at the top of `knowledge.py`.

### W4 — `setTimeout(500)` is a fragile heuristic for cache invalidation

**Location:** `web/src/pages/IntelligencePage.tsx:106`

The 500 ms delay before invalidating `recentIntelligence` is a timing guess, not a guarantee.
On a slow or loaded machine (or under test), the background task may not have committed by
then. The chat path does this correctly by invalidating in `onSuccess` (after the server
responds). The ask/search paths can't do that directly because they return before the
background task completes, but a better approach is to have the API return a flag or simply
accept slightly stale history (the rail refreshes on next navigation anyway). The current
approach will produce a stale rail occasionally in normal use.

This is a UX defect, not a correctness defect. Flag for a follow-up if it causes complaints.

### W5 — Migration index shape diverges from ORM model index

**Location:** `migrations/versions/c7f2d9e1a4b8_intelligence_sessions.py:50`

The migration creates the index with `sa.text("updated_at DESC")` (explicit descending order).
The ORM `Index` declaration is `Index("ix_intelligence_sessions_updated_at", "updated_at")`
with no explicit sort order. These produce different index definitions in Postgres. For
`list_recent ORDER BY updated_at DESC`, the DESC index is marginally better. The ORM model
should match:
```python
Index("ix_intelligence_sessions_updated_at", IntelligenceSession.updated_at.desc())
```

---

## Pattern Violations

- `processing` router is imported directly in `app.py` but absent from `routers/__init__.py`
  and `__all__`. This pre-exists the feature and is not introduced here, but the new
  `intelligence` entry was added to `__init__.py` while `processing` still is not. Not a
  blocker; noted for consistency.

---

## Suggestions

- The `record_session` docstring says "Normalises … truncate to 500 chars" — the constant
  `_QUERY_MAX_LEN = 500` makes this accurate, but documenting the constant's purpose at
  declaration site (already done with the comment) is good; no change needed there.
- `first_sentence` handles `".\n"` as a separator but this case has no test. Low risk given
  the `". "` case is tested, but worth adding a parametrize case.

---

## What's Good

- The upsert is correctly atomic: `pg_insert(...).on_conflict_do_update(...)` with
  `index_elements=["mode", "query"]` matches the unique constraint. No two-step select/insert race condition.
- `record_session` is genuinely exception-safe: the `try/except` wraps the entire DB block
  and logs at WARNING, never propagates. Correct for a BackgroundTask.
- The `first_sentence` fallback chain (period-space, period-newline, 120-char truncation) is
  clean and the idx==0 guard for leading periods is a subtle correctness detail handled well.
- `BackgroundTasks` addition to `answer` and `search` in `query.py` does not change response
  shape or contract at all.
- Test isolation is solid: `conftest.py` truncates all tables between tests so no state leaks.
- Migration chain is correct: `c7f2d9e1a4b8 → a1b2c3d4e5f6 → f3a9c1d2e8b5 → ...`
- TypeScript side is minimal and correct: invalidation in `onSuccess` for chat is the right
  hook; the `seededRef` guard prevents duplicate chat seeds on re-renders.

---

## Test Gap Table

| File | Changed lines | Test file | Coverage |
|---|---|---|---|
| `src/hermione/models/knowledge.py` | 308–323 (new model) | `tests/test_intelligence.py` | `test_model_exists` covers import + tablename + column set. ✓ |
| `migrations/versions/c7f2d9e1a4b8_intelligence_sessions.py` | all | — | No migration test (consistent with rest of codebase). Acceptable. |
| `src/hermione/intelligence/__init__.py` | all | — | Package init only; no test needed. |
| `src/hermione/intelligence/service.py` | `record_session` | `tests/test_intelligence.py` | Insert, upsert, case-insensitive dedup, error swallowing — ✓. `".\n"` separator branch not tested — LOW. |
| `src/hermione/intelligence/service.py` | `list_recent` | `tests/test_intelligence.py` | Ordering + limit — ✓ |
| `src/hermione/intelligence/service.py` | `first_sentence` | `tests/test_intelligence.py` | 6 parametrize cases — ✓. `".\n"` branch not covered — LOW. |
| `src/hermione/api/schemas.py` | lines 77–113 | `tests/test_intelligence.py` | Exercised via endpoint tests. ✓ |
| `src/hermione/api/routers/intelligence.py` | `get_recent` | `tests/test_intelligence.py` | Empty + non-empty cases — ✓ |
| `src/hermione/api/routers/intelligence.py` | `chat` | `tests/test_intelligence.py` | Happy path, empty messages, no-user-message — ✓ |
| `src/hermione/api/routers/query.py` | `answer` BackgroundTask | `tests/test_intelligence.py:221` | Mock patch path is WRONG (W1) — test passes accidentally via empty-DB early exit. Behavior is correct; test is misleading. MEDIUM |
| `src/hermione/api/routers/query.py` | `search` BackgroundTask | `tests/test_intelligence.py:253` | Same issue as above (W1). MEDIUM |
| `web/src/pages/IntelligencePage.tsx` | invalidation logic | — | No widget test for IntelligencePage exists. Consistent with rest of web/ (no React tests in this project). Acceptable given single-user local tool context. |

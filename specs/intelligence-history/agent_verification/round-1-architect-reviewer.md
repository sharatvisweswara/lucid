# Round 1 Architect Review — intelligence-history

## VERDICT: NEEDS REVISION

## Summary

The plan is well-scoped and the overall approach is sound for a single-user local tool. Four
issues must be resolved before coding starts: an incomplete router registration step that will
cause an ImportError at startup, an underspecified session lifecycle in the BackgroundTask path,
an upsert implementation constraint that needs to be explicit to avoid IntegrityError under
double-submit, and an unhandled empty-input path in the chat endpoint.

---

## Instruction Compliance

The plan covers everything asked for: DB table + migration, SQLAlchemy model, service module,
two new endpoints, hooks in existing query endpoints, router registration, schemas, and tests.
The TDD structure is explicit. Rollback steps exist for each phase. No scope creep. No missed
requirements.

---

## Critical Issues (must fix before proceeding)

### A1 [CRITICAL] — Router __init__.py not updated
**Location:** `specs/intelligence-history/README.md` Phase 2, Step 3; `src/hermione/api/routers/__init__.py`

`app.py` imports routers via `from hermione.api.routers import (capabilities, ..., query, ...)`.
Those names resolve through `src/hermione/api/routers/__init__.py`, which has an explicit import
list and `__all__`. The plan says "Add intelligence import + entry in the router loop in app.py"
but does not mention updating `routers/__init__.py`. If only `app.py` is changed, Python raises
`ImportError` at startup because `intelligence` is not exported from the package init.

**Fix:** Add `intelligence` to both the import block and `__all__` in
`src/hermione/api/routers/__init__.py` as part of Phase 2, Step 3. Name this file explicitly in
the "Files modified" list.

---

## Warnings (should fix)

### A2 [HIGH] — BackgroundTask session lifecycle is unspecified
**Location:** `specs/intelligence-history/README.md` Architecture diagram; `src/hermione/db.py`

FastAPI BackgroundTasks run after the response is sent on the same event loop. `record_session`
must open its own DB session. The plan does not state whether `record_session` accepts a session
parameter or manages its own. If an implementer passes in a request-scoped session, that session
may be closed by the time the task executes, producing `InvalidRequestError: Session is closed`.

**Fix:** Explicitly state in the spec that `record_session` is session-autonomous: it calls
`async_session()` internally and owns the session lifetime. Never accept a session parameter.
This matches the pattern used by every existing service function in the codebase
(`query/service.py`, `docs/service.py`, etc.).

### A3 [HIGH] — Upsert must be a single atomic INSERT ... ON CONFLICT, not ORM merge
**Location:** `specs/intelligence-history/README.md` Architecture diagram; `spec_audit.md` F6

spec_audit.md F6 says concurrent upserts are "harmless thanks to ON CONFLICT DO UPDATE." That's
true only if the implementation uses a single atomic SQL statement. If the implementer uses a
two-step select-then-insert (or SQLAlchemy ORM `session.merge()`), two concurrent requests for
the same (mode, query) will both attempt the INSERT before either sees the conflict row, and the
second will raise `IntegrityError`.

**Fix:** Explicitly require in the Phase 1 spec that `record_session` uses
`sqlalchemy.dialects.postgresql.insert(...).on_conflict_do_update(index_elements=['mode', 'query'], ...)`.
The `entities` table in this codebase uses the same `UniqueConstraint` pattern and is a
precedent. A two-step ORM approach is not acceptable here.

### A4 [HIGH] — Chat endpoint has no validation for empty/missing user message
**Location:** `specs/intelligence-history/README.md` POST /intelligence/chat endpoint

The plan calls `answer(last_user_msg)` where `last_user_msg` is the last `role='user'` message.
Three unhandled cases:
1. `messages` is an empty list — `last_user_msg` is None, `answer(None)` raises TypeError.
2. No message has `role='user'` — same outcome.
3. The last user message is an empty or whitespace string — `answer("")` returns "No relevant
   content found", and `record_session` inserts a row with `query=''`. Every subsequent empty
   chat attempt then hits the same conflict row and silently updates it, masking the input error.

**Fix:** Add explicit validation at the top of the chat handler. Return HTTP 422 if:
- `messages` is empty
- no message has `role='user'`
- the last user message text is empty or whitespace-only

Add `test_post_chat_empty_messages` and `test_post_chat_no_user_message` to the TDD plan.

### A5 [MEDIUM] — Hardcoded migration filename will break with task migrate:new
**Location:** `specs/intelligence-history/README.md` Phase 0, Step 1

All existing migration files use Alembic-generated revision IDs. The spec pre-assigns
`c7f2d9e1a4b8` manually. When the implementer runs `task migrate:new -- "add intelligence_sessions"`,
Alembic generates a different random ID. The spec's filename is then wrong, and the implementer
may either create a misnamed file or create a duplicate revision conflict.

**Fix:** Remove the hardcoded filename. Replace Step 1 with: "Run `task migrate:new -- \"add
intelligence_sessions\"` to generate the file. Define the table schema as described below."

### A6 [MEDIUM] — RecentIntelligenceItemModel fields are not enumerated
**Location:** `specs/intelligence-history/README.md` Phase 2, Step 1; `src/hermione/api/schemas.py`

`schemas.py` docstring states: "Field names and shapes here are canonical — they match the
TypeScript types in `web/src/data/types.ts` exactly." The plan names
`RecentIntelligenceItemModel` but does not define its fields. Without the field list, the
TypeScript type cannot be written alongside it and the implementation is underspecified.

**Fix:** Before Phase 2 implementation, enumerate fields and types for all four new Pydantic
models. At minimum `RecentIntelligenceItemModel` needs: `id: int`, `mode: str`, `query: str`,
`preview: str`, `updated_at: datetime`. Align with the TypeScript types that will need to match.

---

## Suggestions (nice to have)

### A7 [MEDIUM] — record_session has no timeout
**Location:** `specs/intelligence-history/README.md` risk audit

BackgroundTasks run on the main async event loop. A slow DB or exhausted connection pool will
suspend `record_session` and delay the next request. The spec acknowledges DB errors but not
timeout. For a local single-user tool this is probably acceptable, but it should be a stated
decision.

**Recommendation:** Either wrap in `asyncio.wait_for(..., timeout=2.0)` catching
`asyncio.TimeoutError`, or explicitly note in the spec that no timeout is needed and why.

### A8 [LOW] — Phase 2 rollback leaves DB table with data
**Location:** `specs/intelligence-history/README.md` Phase 2 rollback

The Phase 2 rollback says revert code files. It does not mention that the `intelligence_sessions`
table (from Phase 0) remains in the DB with accumulated session rows. Separately running Phase 0
rollback drops all that data. This is fine for a local tool but should be stated.

**Recommendation:** Add a note: "If Phase 0 migration was applied, run `alembic downgrade -1`
separately to drop the table."

### A9 [LOW] — first_sentence split on period is fragile
**Location:** `specs/intelligence-history/README.md` Decisions made

Splitting preview on the first period will produce a one-word or empty string for RAG answers
that start with a decimal (`3.14`), URL (`https://...`), or abbreviation (`Dr. Smith`).

**Recommendation:** Match on `r'\.\s+[A-Z]'` (period followed by whitespace and uppercase), or
use the first 120 chars unconditionally. The char limit alone is sufficient UX.

---

## What's Good

- The three-mode unified sessions table is the right call. One table, one history rail, no fan-out.
- Correctly deferred multi-turn chat. Adding a stub now that does single-turn RAG is the right tradeoff.
- 500-char truncation on the query field before upsert is the correct defense for B-tree index limits.
- try/except + WARNING log in `record_session` is the right pattern for a fire-and-forget path.
- Phase structure is genuinely reversible: Phase 0 is purely additive, Phase 1 is files-only, Phase 2 is code wiring.
- Using `updated_at` ordering for "recent" is correct for the upsert model — it floats re-run queries to the top.

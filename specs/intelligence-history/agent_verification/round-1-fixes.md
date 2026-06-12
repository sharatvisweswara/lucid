# Round 1 Fixes

## A1 (CRITICAL) — routers/__init__.py missing from Phase 2
Fixed: Phase 2 Step 3 now explicitly calls out updating `src/hermione/api/routers/__init__.py`
(add `intelligence` to imports and `__all__`) as a distinct step before the `app.py` change.
Files modified list updated accordingly.

## A2 / T3 (HIGH) — BackgroundTask session lifecycle ambiguous
Fixed: Architecture section and Phase 1 spec now explicitly require `record_session` to be
session-autonomous (calls `async_session()` internally, never accepts a session parameter).
Test notes for `test_answer_records_session` and `test_search_records_session` now include
`await asyncio.sleep(0)` and a comment explaining the ASGI BackgroundTask lifecycle.

## A3 (HIGH) — Upsert must be atomic
Fixed: Phase 1 spec now explicitly requires the PostgreSQL dialect
`insert().on_conflict_do_update(index_elements=["mode", "query"], ...)` — a single atomic
statement, not ORM merge or two-step.

## A4 / T1 / T2 (CRITICAL/HIGH) — Empty messages or no-user-message crashes chat endpoint
Fixed: Architecture diagram and Phase 2 spec now require a guard at the top of the chat
handler: filter `messages` by `role == "user"`; raise `HTTPException(422)` if the filtered
list is empty. Tests `test_post_chat_empty_messages` and `test_post_chat_no_user_message`
added to the TDD plan.

## T4 (HIGH) — first_sentence returns empty string on degenerate inputs
Fixed: Phase 1 spec now requires `.strip()` after extraction and a fallback to `text[:120].strip()`
if the result is empty. Parametrized unit test `test_first_sentence` added to TDD plan.

## T5 (HIGH) — Case-sensitive unique key creates phantom duplicates
Fixed: Architecture section and Phase 1 spec now require
`query.strip().lower()[:500]` normalisation inside `record_session` before upsert.
Test `test_record_session_case_insensitive_dedup` added.

## A5 (MEDIUM) — Hardcoded migration filename
Fixed: Phase 0 spec now says to write the migration file manually with a fresh hex prefix,
not via `task migrate:new --autogenerate`.

## A6 (MEDIUM) — RecentIntelligenceItemModel fields unspecified
Fixed: Phase 2 Step 1 now enumerates all four new Pydantic models with their fields and types.

## TM1 (MEDIUM) — Prompt injection via role="system"
Acknowledged in threat model. The chat endpoint only uses `last_user_msg` content (the
extracted content string) as the question parameter to `answer()`. It never passes the
messages array to the LLM. The system prompt is hard-coded inside `hermione.llm.answer()`.
A role="system" entry in the messages list is simply ignored by the filter. No code change
needed; the design already avoids this by construction.

## T6 (MEDIUM) — DB failure in record_session must be tested
Fixed: `test_record_session_db_error` added to Phase 1 TDD plan.

## T7 (MEDIUM) — preview column must be Text not String
Fixed: Phase 0 spec now explicitly states `preview TEXT NOT NULL DEFAULT ''` — Text, not String.

## A7 / TM2 / T8 / A8 / A9 (MEDIUM/LOW) — Deferred
- A7 (timeout on record_session): single-user local tool; no timeout added; noted in risk audit.
- TM2 (retention policy): noted in threat model; no expiry today; `created_at` present for
  future cleanup.
- T8 (mode enum): `CHECK (mode IN ('ask', 'search', 'chat'))` constraint added to migration spec.
- A8 (Phase 2 rollback): rollback note now references `alembic downgrade -1`.
- A9 (first_sentence period fragility): handled under T4 fix (strip + fallback).

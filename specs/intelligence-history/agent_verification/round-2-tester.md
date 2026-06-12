# Round 2 Tester Review — intelligence-history

## Verdict: APPROVE

All seven CRITICAL/HIGH/MEDIUM findings from round 1 are FIXED in the updated plan.
Two new LOW findings added below.

---

## Round-1 Finding Verdicts

### T1 — Empty messages list causes crash
**FIXED.** Phase 2 Step 2 now explicitly requires filtering `messages` by
`role == "user"` and raising `HTTPException(status_code=422)` if the filtered
list is empty. `test_post_chat_empty_messages` added to TDD plan.

### T2 — No user-role entry passes assistant content to answer()
**FIXED.** Same guard as T1 covers this case. `test_post_chat_no_user_message`
added to TDD plan.

### T3 — BackgroundTask timing in ASGI tests
**FIXED.** Phase 2 test notes require `await asyncio.sleep(0)` after each
client call plus a comment explaining the ASGI BackgroundTask lifecycle.
Phase 1 confirms `record_session` is session-autonomous (opens its own
`async_session()`), which is required for this pattern to work correctly.

### T4 — first_sentence returns empty for degenerate inputs
**FIXED.** Phase 1 now explicitly requires `.strip()` after candidate extraction
and a fallback to `text[:120].strip()` if the result is empty. Parametrized
`test_first_sentence` added covering: empty string, whitespace-only, leading
period, 200-char no-period input.

### T5 — Case-sensitive unique key creates phantom duplicates
**FIXED.** Architecture section and Phase 1 both require
`query.strip().lower()[:500]` normalization in `record_session` before upsert.
`test_record_session_case_insensitive_dedup` added.

### T6 — DB failure in record_session is silent
**FIXED.** Phase 1 requires `try/except Exception as e: log.warning(...)` wrapping
the entire DB block. `test_record_session_db_error` (mock raises OperationalError;
assert no exception escapes + WARNING logged) added to TDD plan.

### T7 — preview column type must be Text
**FIXED.** Phase 0 schema notes explicitly specify `preview TEXT NOT NULL DEFAULT ''`.

### T8 — mode field accepts any string
**FIXED.** Phase 0 schema notes require
`CHECK (mode IN ('ask', 'search', 'chat'))` in the migration DDL.

---

## New Findings

### [NEW-1] Citation type dependency not declared in spec (LOW)

**Location:** `src/hermione/api/schemas.py` — `ChatMessageResponseModel`

`ChatMessageResponseModel` includes `citations: list[Citation]`. The spec does
not state whether `Citation` already exists in `schemas.py` or whether it needs
to be added as part of this feature. If it doesn't exist at implementation time,
the module will fail to import and all endpoints will return 500 on startup.

**Fix:** Phase 2 Step 1 should note whether `Citation` is an existing type or
a new one to add. If new, its fields (`id`, `url`, `title`, `snippet` or
equivalent) must be listed alongside the other new models.

**Test:** The existing test suite implicitly covers this — any import error
surfaces immediately when the test client initializes. Not a new test needed;
just a spec clarification.

### [NEW-2] updated_at clock source unspecified (LOW)

**Location:** `record_session` upsert — `set_={"updated_at": ...}`

The spec requires updating `updated_at` on conflict but does not specify whether
to use SQL `func.now()` (DB transaction time) or a Python `datetime.utcnow()`
(application time). Using a Python-side value is fine for a single-user local
tool, but if the implementation uses `func.now()` and the column was created
without a timezone-aware type, there could be a subtle UTC/local mismatch in
display. Not a correctness bug, but worth one line in the spec.

**Fix:** State explicitly: `set_={"updated_at": func.now()}` (preferred — DB
controls the clock, no tz mismatch) or document that Python-side UTC is used.

---

## Edge Cases Properly Handled (round 2 credit)

- Upsert is atomic via `INSERT ... ON CONFLICT DO UPDATE` — no TOCTOU window.
- Query normalization (`strip().lower()[:500]`) happens before the upsert, so
  the conflict index and stored value are always consistent.
- `record_session` is session-autonomous — no risk of sharing a closed session
  with the parent request handler.
- `first_sentence` fallback chain is now fully specified for all degenerate inputs.
- `routers/__init__.py` update explicitly called out as a distinct step (was
  missing from the original plan).
- Migration uses a manually chosen hex prefix — avoids autogenerate noise.

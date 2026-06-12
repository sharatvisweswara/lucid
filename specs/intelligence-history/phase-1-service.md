# Phase 1 — Intelligence service

## Goal

Implement `record_session` (upsert) and `list_recent` (query) functions in a new
`hermione.intelligence` service module.

## Scope

**In:**
- `src/hermione/intelligence/__init__.py` (new, empty)
- `src/hermione/intelligence/service.py` (new — record_session, list_recent, first_sentence)

**Out (explicitly):**
- API routes (Phase 2)
- Any frontend changes

## Files to be modified (exhaustive)

- `src/hermione/intelligence/__init__.py` — package marker
- `src/hermione/intelligence/service.py` — service functions

## Tests to be added (all already in test_intelligence.py from Phase 0 commit)

- `test_record_session_insert` — new (mode, query) creates one row
- `test_record_session_upsert` — same (mode, query) updates preview, stays 1 row
- `test_record_session_case_insensitive_dedup` — case-folded duplicates are merged
- `test_list_recent_ordering` — rows ordered latest updated_at first
- `test_list_recent_limit` — limit respected
- `test_record_session_db_error` — DB exception swallowed, WARNING logged
- `test_first_sentence` (parametrized) — degenerate and normal inputs

## Verification criteria

- [ ] All Phase 1 tests RED before impl, GREEN after
- [ ] Existing 219 tests still pass (zero regressions)
- [ ] `record_session("ask", "hello", "p")` creates a row in test DB
- [ ] Running same call twice yields 1 row with updated preview

## Rollback

| Action | Time | Data risk |
|---|---|---|
| Delete `src/hermione/intelligence/` directory | 1 min | None — DB not touched |

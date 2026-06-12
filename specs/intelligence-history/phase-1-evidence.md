# Phase 1 — Hard Evidence

## Test runs

### Phase 1 service tests
```
$ uv run pytest tests/test_intelligence.py -k "record_session or list_recent or first_sentence or db_error" -v
...
12 passed, 8 deselected in 0.98s
```

All 12 tests PASSED:
- test_record_session_insert
- test_record_session_upsert
- test_record_session_case_insensitive_dedup
- test_list_recent_ordering
- test_list_recent_limit
- test_record_session_db_error
- test_first_sentence[-] (empty string)
- test_first_sentence[   -] (whitespace)
- test_first_sentence[Hello world.-Hello world.]
- test_first_sentence[First sentence. Second sentence.-First sentence.]
- test_first_sentence[AAA...-AAA...] (truncation to 120)
- test_first_sentence[. starts with period-. starts with period]

## Full pre-existing test suite (regression check)
```
$ uv run pytest tests/ -q --ignore=tests/test_intelligence.py
219 passed in 32.56s
```

## Summary
- Service tests: 12 passed, 0 failed, 0.98s
- Full pre-existing suite: 219 passed, 0 failed (unchanged baseline)

## Build
No compiled artifacts. Import verified.

## Before vs after
- Before: `hermione.intelligence` module did not exist
- After: `record_session`, `list_recent`, `first_sentence` all importable and tested

## Deviation from plan
`first_sentence` required a fix for the leading-period edge case (idx > 0 guard).
The test expectation was correct; the initial impl matched `". "` at position 0
and returned only the period. Fix: skip matches at idx == 0.

## Reproducibility
1. `git checkout <phase-1-commit>`
2. `uv run pytest tests/test_intelligence.py -k "record_session or list_recent or first_sentence or db_error" -v`
3. Observe: 12 passed

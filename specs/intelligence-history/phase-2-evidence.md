# Phase 2 — Hard Evidence

## Test runs

### Phase 2 API tests
```
$ uv run pytest tests/test_intelligence.py -k "recent or chat or records_session" -v
...
9 passed, 11 deselected in 1.85s
```

### Full intelligence test file
```
$ uv run pytest tests/test_intelligence.py -v
20 passed in 1.69s
```

### Full pre-existing test suite (regression check)
```
$ uv run pytest tests/ -q
239 passed in 29.04s
```

## Summary
- New API tests: 9 passed (Phase 2); 20 total in test_intelligence.py
- Full suite: 239 passed, 0 failed (219 pre-existing + 20 new)
- TypeScript: `npx tsc --noEmit` — clean, no errors

## Build
Python: import verified. TypeScript: tsc --noEmit passes clean.

## Deviation from plan
- Test patch path was `hermione.intelligence.router.answer` in the written test;
  corrected to `hermione.api.routers.intelligence.answer` to match the actual
  module location. The intent was the same; the path was slightly off.

## Before vs after
- Before: `GET /api/intelligence/recent` → 404; `POST /api/intelligence/chat` → 404
- After: both endpoints respond correctly; answer/search endpoints record sessions
  via BackgroundTasks

## Reproducibility
1. `git checkout <phase-2-commit>`
2. `uv run pytest tests/test_intelligence.py -v`
3. Observe: 20 passed

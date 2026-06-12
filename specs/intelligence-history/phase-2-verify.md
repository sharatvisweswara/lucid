# Phase 2 — Verification Plan

## Pre-flight

| Check | Command | Pass criteria |
|---|---|---|
| Phase 2 tests fail | `uv run pytest tests/test_intelligence.py -k "recent or chat or records_session" -v` | FAILED (404) |

## Post-implementation

| Check | Command | Pass criteria |
|---|---|---|
| Phase 2 tests pass | `uv run pytest tests/test_intelligence.py -k "recent or chat or records_session" -v` | 7 PASSED |
| Full suite passes | `uv run pytest tests/ -x -q` | 232+ passed, 0 failed |
| Recent endpoint live | `curl -s http://localhost:8000/api/intelligence/recent \| jq length` | `0` on empty DB |

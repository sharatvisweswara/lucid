# Phase 1 — Verification Plan

## Pre-flight

| Check | Command | Pass criteria |
|---|---|---|
| Phase 1 tests fail | `uv run pytest tests/test_intelligence.py -k "record_session or list_recent or first_sentence" -v` | Import or collection error / FAILED |

## Post-implementation

| Check | Command | Pass criteria |
|---|---|---|
| Phase 1 tests pass | `uv run pytest tests/test_intelligence.py -k "record_session or list_recent or first_sentence or db_error" -v` | All PASSED |
| No regressions | `uv run pytest tests/ -x -q` | same baseline (220+ passing) |
| Service importable | `uv run python -c "from hermione.intelligence.service import record_session, list_recent, first_sentence; print('ok')"` | `ok` |

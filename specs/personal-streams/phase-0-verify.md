# Phase 0 — Verification Plan

## Pre-flight
| Check | Command | Pass criteria |
|---|---|---|
| New tests RED before impl | `uv run pytest tests/test_stream_models.py -v` | All 6 tests fail (ImportError or missing model) |
| Existing tests pass | `uv run pytest tests/ -v --ignore=tests/test_stream_models.py` | All existing tests green |

## Post-implementation
| Check | Command | Pass criteria |
|---|---|---|
| New tests GREEN | `uv run pytest tests/test_stream_models.py -v` | 6 passed, 0 failed |
| No regressions | `uv run pytest tests/ -v` | All tests green |
| Build clean | `uv run ruff check src/ tests/` | Exit 0, no errors |
| Migration up | `uv run alembic upgrade head` | Exit 0 |
| Migration round-trip | `uv run alembic downgrade -1 && uv run alembic upgrade head` | Exit 0 both |

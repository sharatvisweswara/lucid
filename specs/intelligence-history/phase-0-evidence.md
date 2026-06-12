# Phase 0 — Hard Evidence

## Test runs

### Unit test
```
$ uv run pytest tests/test_intelligence.py::test_model_exists -v
...
tests/test_intelligence.py::test_model_exists PASSED
1 passed in 1.11s
```

## Full pre-existing test suite (regression check)
```
$ uv run pytest tests/ -x -q --ignore=tests/test_intelligence.py
...
219 passed in 31.06s
```

## Summary
- Unit: 1 passed, 0 failed, 1.11s
- Full pre-existing suite: 219 passed, 0 failed (unchanged baseline)

## Build
No compiled artifacts — Python; import verified via test.

## Live samples
```python
from hermione.models.knowledge import Base
"intelligence_sessions" in Base.metadata.tables  # True
IntelligenceSession.__tablename__  # "intelligence_sessions"
```

## Before vs after
- Before: `IntelligenceSession` not importable; `Base.metadata.tables` had no `intelligence_sessions`
- After: model importable; table registered in metadata; migration file ready

## Reproducibility
1. `git checkout <this-commit>`
2. `uv run pytest tests/test_intelligence.py::test_model_exists -v`
3. Observe: 1 passed

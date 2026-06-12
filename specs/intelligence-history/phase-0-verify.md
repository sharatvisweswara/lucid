# Phase 0 — Verification Plan

## Pre-flight

| Check | Command | Pass criteria |
|---|---|---|
| New test file absent | `find tests/ -name test_intelligence.py` | Not found |
| Model class absent | `grep -n IntelligenceSession src/hermione/models/knowledge.py` | No output |
| Migration absent | `ls migrations/versions/ \| grep c7f2d9e1a4b8` | No output |

## Post-implementation

| Check | Command | Pass criteria |
|---|---|---|
| New tests pass | `python -m pytest tests/test_intelligence.py::test_model_exists -v` | 1 passed |
| No regressions | `python -m pytest tests/ -x -q` | same count as pre-phase |
| Model importable | `python -c "from hermione.models.knowledge import IntelligenceSession; print(IntelligenceSession.__tablename__)"` | `intelligence_sessions` |
| Table in metadata | `python -c "from hermione.models.knowledge import Base; print('intelligence_sessions' in Base.metadata.tables)"` | `True` |

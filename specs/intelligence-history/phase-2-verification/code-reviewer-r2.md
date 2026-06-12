# Code Review — Round 2 (Phase 2: Intelligence History)

**Verdict: APPROVE**

Round-1 findings W1, W2, W3 are fully fixed. W4 was acknowledged as an acceptable
UX tradeoff (no fix required). W5 (Index sort order) is still not fixed but does not
block approval — explained below.

---

## Round-1 Findings Status

### W1 — Wrong mock patch paths in BackgroundTask integration tests
**FIXED.**

`tests/test_intelligence.py:224-225` now patches
`hermione.api.routers.query._answer` and `hermione.api.routers.query._search`
respectively. The mocks now intercept the actual call site (the module-level bound
alias in query.py) rather than the source module. Both tests exercise the full
`record_session` code path intentionally, not by accident.

### W2 — Deferred local import of `sqlalchemy.text` inside `record_session`
**FIXED.**

`src/hermione/intelligence/service.py:6` now has `from sqlalchemy import select,
text as _text` at the module level, consistent with every other import in the file.

### W3 — `IntelligenceSession` ORM model missing CheckConstraint
**FIXED.**

`src/hermione/models/knowledge.py:322` now includes:
```python
CheckConstraint("mode in ('ask', 'search', 'chat')", name="ck_intelligence_sessions_mode"),
```
`Base.metadata.create_all` (used by the test `conftest.py`) now creates the table
with the constraint present. ORM model and migration are in agreement.

### W4 — 500ms setTimeout for cache invalidation is a timing heuristic
**ACKNOWLEDGED / NOT FIXED (acceptable).**

Single-user local tool; the tradeoff is documented. No change required.

### W5 — Migration creates DESC index; ORM model declares plain (ASC) index
**NOT FIXED.**

`src/hermione/models/knowledge.py:324` still declares:
```python
Index("ix_intelligence_sessions_updated_at", "updated_at"),
```
The migration (`migrations/versions/c7f2d9e1a4b8_intelligence_sessions.py:49-53`)
creates the index with `sa.text("updated_at DESC")`.

These remain divergent. However:
- The semantic impact is low: Postgres can use a DESC index to satisfy
  `ORDER BY updated_at DESC` queries, but an ASC index on the same column
  satisfies those queries just as well in practice (Postgres scans it
  backwards). For a low-volume single-user table the performance difference
  is negligible.
- The autogenerate divergence (alembic detecting a "removed/added" constraint
  on the next `migrate:new` run) is the real ongoing cost.

This remains a warning-level issue. It is not a blocker for approval given the
single-user context and the fact that all critical and medium issues are resolved.

**Recommendation:** In the next migration or as a standalone clean-up, update the
ORM model to match:
```python
Index("ix_intelligence_sessions_updated_at", IntelligenceSession.updated_at.desc()),
```

---

## New Findings

None. No new issues were identified during this round.

---

## Test Gap Table

| File | Changed lines | Test file | Coverage |
|---|---|---|---|
| `src/hermione/models/knowledge.py` | 321-325 | `tests/test_intelligence.py` | CheckConstraint present — covered via conftest `create_all` path |
| `src/hermione/intelligence/service.py` | 6 | `tests/test_intelligence.py` | Import-level change; all 20 service tests continue to pass |
| `tests/test_intelligence.py` | 224-225, 255 | self | Patch paths corrected; tests now test claimed behavior |

---

## Summary

All three actionable round-1 findings (W1 critical mock path, W2 style, W3 schema
divergence) are fixed. W5 (index sort order) remains a minor divergence between ORM
model and migration that will surface only in alembic autogenerate. It does not affect
correctness or test coverage. The feature is ready to ship.

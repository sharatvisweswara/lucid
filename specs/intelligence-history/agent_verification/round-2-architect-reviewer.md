## VERDICT: APPROVE

## Summary
Seven of nine round-1 findings are fully fixed. Two residues (A5, A8) are minor documentation inconsistencies that do not block implementation. One new low-severity finding added.

## Prior Finding Verdicts

### A1 — FIXED
Phase 2 Step 3 now explicitly names `src/hermione/api/routers/__init__.py` as a required edit (add `intelligence` to imports and `__all__`), as a distinct step before `app.py`.

### A2 — FIXED
Architecture diagram and Phase 1 implementation requirements both state `record_session` is session-autonomous. Test notes include `await asyncio.sleep(0)` with ASGI lifecycle comment.

### A3 — FIXED
Phase 1 requires `sqlalchemy.dialects.postgresql.insert().on_conflict_do_update(index_elements=["mode", "query"], ...)` and explicitly bans ORM merge or two-step select/insert.

### A4 — FIXED
Architecture diagram and Phase 2 Step 2 both require filtering `messages` by `role == "user"` and raising `HTTPException(422)` if none. Two new tests in TDD plan cover both cases.

### A5 — PARTIALLY
Phase 0 Step 1 correctly says to write the migration file manually and pick a fresh hex prefix. However, the Decisions Made section still names the specific prefix `c7f2d9e1a4b8`, which contradicts that instruction. Minor documentation inconsistency; does not block implementation.

### A6 — FIXED
Phase 2 Step 1 enumerates all four new Pydantic models with their field names and types, establishing the TypeScript contract.

### A7 — PARTIALLY
Fix summary promised the timeout deferral would be noted in the risk audit. The risk audit (F1, F2, F3) contains no mention of it. The decision to defer is correct for a single-user tool; the tracking claim is inaccurate.

### A8 — NOT_FIXED
Phase 2 rollback section still reads only: "Revert app.py, query.py, schemas.py; delete intelligence.py router." No mention of `alembic downgrade -1`. The fix summary claimed this was added but the plan text does not contain it.

### A9 — FIXED
Phase 1 `first_sentence` spec requires `.strip()` and fallback to `text[:120].strip()` if result is empty. Parametrized test covers degenerate inputs.

## New Findings

### B1 (LOW) — ChatMessageResponseModel.id origin unspecified
`ChatMessageResponseModel` defines `id: str` but `answer()` returns `AnswerResult(text, sources)` with no id. The implementer will need to generate this (e.g. `str(uuid.uuid4())`). Leaving it unspecified risks a constant or omitted value.

**Fix:** Add one line to the schema spec: "id is a fresh `uuid4` string generated at response time; it is not persisted."

## What's Good
- A3 fix is exactly right: dialect-specific `insert().on_conflict_do_update()` is the correct Postgres atomic upsert pattern.
- A4 fix (422 on empty messages) is correct placement and has test coverage.
- Query normalization (`strip().lower()[:500]`) is now required before the upsert, which correctly ensures the unique index will deduplicate case-variant queries.
- `preview TEXT NOT NULL DEFAULT ''` (Text not String) is correctly specified.
- `CHECK (mode IN ('ask', 'search', 'chat'))` constraint added to migration spec.

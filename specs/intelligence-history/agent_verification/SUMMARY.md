# Agent Verification — Stage 3 Consolidated

| Reviewer | R1 verdict | R2 verdict | R3 verdict | Final |
|---|---|---|---|---|
| architect-reviewer | needs_revision (2C/5H/2M) | approve | n/a | APPROVE |
| tester | needs_revision (2C/3H/3M) | approve | n/a | APPROVE |
| threat-modeler | needs_revision (0C/0H/2M/2L) | needs_revision (TM2 partial) | approve | APPROVE |

## What was actually broken (categories from round 1)

### Category 1: Missing __init__.py registration gap (A1 CRITICAL)
The plan said to update app.py but missed that src/hermione/api/routers/__init__.py
also needs intelligence added. Fixed: Phase 2 Step 3 now names both files explicitly.

### Category 2: Chat endpoint unvalidated user message extraction (A4/T1/T2 CRITICAL)
Empty messages list or all-assistant messages would crash or pass garbage to answer().
Fixed: added role == "user" filter guard + HTTPException(422), with both tests in the TDD plan.

### Category 3: Upsert atomicity not specified (A3 HIGH)
Using ORM merge or two-step select/insert would raise IntegrityError on concurrent double-submit.
Fixed: plan now requires sqlalchemy.dialects.postgresql.insert().on_conflict_do_update().

### Category 4: Query normalization missing (T5 HIGH)
Case differences would create phantom duplicate history rows.
Fixed: query.strip().lower()[:500] normalization required before upsert.

### Category 5: first_sentence degenerate inputs (T4/A9 HIGH/LOW)
Empty/whitespace inputs produced empty preview strings.
Fixed: .strip() + fallback to text[:120].strip() required; parametrized tests added.

### Category 6: created_at column missing from schema spec (TM2 MEDIUM)
The original schema notes omitted created_at, preventing future retention cleanup.
Fixed: explicit created_at TIMESTAMPTZ NOT NULL DEFAULT now() column in Phase 0 spec.

### Category 7: BackgroundTask session lifecycle (A2 HIGH)
Plan was ambiguous about whether record_session accepted a caller-provided session.
Fixed: record_session is now explicitly session-autonomous; test timing note added.

## Deferred (with rationale)

- A7 (timeout on record_session): single-user local tool; deferred indefinitely.
- TM3 (preview PII cascade-delete): documented in schema notes; out of scope here.

## Carryover artifact

tester_edge_cases.json — 8 scenarios for Stage 4 TDD seeding.

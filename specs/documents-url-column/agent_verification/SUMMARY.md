# Agent Verification — Stage 3 Consolidated

| Reviewer | R1 verdict | R2 verdict | Final |
|---|---|---|---|
| architect-reviewer | needs_revision (2C, 2H, 2M, 2L) | approve | APPROVE |
| tester | needs_revision (2C, 3H, 2M) | approve | APPROVE |
| threat-modeler | needs_revision (2H, 2M, 1L) | approve | APPROVE |

## What was actually broken (round 1 categories)

### Category 1: Incomplete ingest coverage
`reprocess_document` (non-stream API reprocess path) was missing. Pre-migration docs reprocessed after deploy would stay `url=NULL` permanently. Fixed: Phase 1 step 5 added.

### Category 2: `process_url_document` block ambiguity
Two-session structure means `doc.url` must be set in block 2 (with the pipeline run), not block 1. Made explicit in plan with exact line references.

### Category 3: Stream dedup `original_link` gap
Legacy fallback OR clause only checked `source_meta["url"]`. RSS fallback rows (which use `original_link`) would duplicate on every poll. Fixed: three-clause OR including `source_meta["original_link"]`.

### Category 4: Null-url wildcard match
`Document.url == None` in SQLAlchemy generates `url IS NULL`, matching all null-url rows. Fixed: explicitly required inside `if url:` guard.

### Category 5: URL validation in `_url_from_meta`
Whitespace-only strings, `javascript:` URLs, relative paths could be stored. Fixed: strip + startswith http(s) guard.

### Category 6: Migration backfill scheme filter
SQL COALESCE had no scheme check, unlike the Python helper. Fixed: CASE WHEN LIKE 'http%' pattern.

### Category 7: Inbox path missing `url`
`InboxDocumentModel` had no `url` field; inbox router used ad-hoc extraction missing the `link` key. Fixed.

### Category 8: Frontend `javascript:` URL rendering
Fixed: backend scheme filter + frontend startsWith("http") check.

## Deferred (with rationale)

- SSRF guard on `acquire_url`: pre-existing, out of scope
- Dedup hijack: pre-existing behavior, single-user app
- `retitle_documents` preferring `Document.url`: non-functional, follow-up
- Circular import risk (inbox router → ingest/service): verify at implementation time

## Carryover artifact

`tester_edge_cases.json` — edge cases for Stage 4 TDD seeding.

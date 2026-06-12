# Hybrid Search Relevance — Spec Audit (Medium)

## What broke / what needs to change

Search already combines vector and full-text candidates, but ranking is too
loose. Weak vector neighbors can survive because rank-only RRF ignores match
strength, and document search pads direct matches with graph-related documents.

## Fix approach

Keep the single Postgres-backed retrieval path. Fetch wider vector and full-text
candidate sets, carry vector distance and text rank through fusion, reject weak
evidence before final ranking, and make graph expansion opt-in instead of the
default document search behavior. Add matching model/migration indexes for title
and section-path full-text matching.

## Files in scope

- `src/hermione/query/service.py` — ranking evidence, thresholds, direct-search default.
- `src/hermione/models/knowledge.py` — full-text index metadata.
- `migrations/versions/` — additive indexes for title and section full-text search.
- `tests/test_query_service.py` — regression tests for direct search and weak vector filtering.

## Rollback

Revert the code and migration. The migration only adds indexes; downgrade drops
those indexes. No user content is rewritten.

## Test plan

- A search with one direct match and one graph-related document returns only the
  direct match by default.
- A vector-only result beyond the relevance distance threshold is rejected.
- A title-only lexical match can be found through full-text search.
- Existing API smoke tests continue to pass.

## Open questions

- [INFORMATIONAL] Exact vector-distance thresholds will need tuning once the eval
  corpus exists; start conservative and make the constants visible in code.

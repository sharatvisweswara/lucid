# Phase 1 — Relevance Fix

## Goal

Make existing search return stronger direct matches without adding another
retrieval system.

## Scope

**In:** query ranking, weak-evidence filtering, title/section full-text matching,
additive full-text indexes, focused regression tests.

**Out:** UI changes, LLM reranking, separate search services, and eval corpus
construction.

## Files modified

- `src/hermione/query/service.py`: direct-search default, wider candidates,
  vector-distance thresholding, weighted full-text query, evidence-weighted RRF.
- `src/hermione/models/knowledge.py`: ORM index metadata for chunk/title/section
  full-text search.
- `migrations/versions/5d7b8e9c1a2f_search_relevance_fts_indexes.py`: additive
  full-text indexes for document title and chunk section path.
- `tests/test_query_service.py`: regression tests for direct defaults, weak
  vector filtering, title lexical matching, blank queries, and explicit expansion.

## Tests added

- `test_search_does_not_expand_related_documents_by_default`
- `test_search_chunks_rejects_weak_vector_only_neighbors`
- `test_search_matches_document_title_as_full_text_signal`
- `test_search_ignores_blank_queries`

## Rollback

Revert the code changes and run the migration downgrade. The migration only adds
indexes, so rollback does not rewrite user documents or chunks.

# Phase 1 — Summary

## Status

Complete.

## What changed

- Search no longer appends graph-related documents by default.
- Vector candidates are filtered by cosine distance before fusion.
- Full-text search uses web-style tsquery parsing and ranks title, section, and
  chunk content with weights.
- RRF now uses evidence strength, not only rank position.
- Blank queries return no results without calling the embedding service.

## Tests

| Category | Count | Status |
|---|---:|---|
| New query tests | 4 | Passing |
| Full suite | 253 | Passing |

## Honest weaknesses

- `_MAX_VECTOR_DISTANCE = 0.85` is a starting threshold. It should be tuned with
  the real eval corpus once available.
- Full-text title weighting joins `documents` at query time. That is fine for a
  local-first corpus now; if the corpus grows large, measure before adding more
  schema.

## Deferred

- Build the eval corpus and tune ranking constants against real false positives
  and false negatives.

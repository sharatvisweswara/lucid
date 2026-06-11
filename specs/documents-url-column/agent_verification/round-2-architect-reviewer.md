## VERDICT: APPROVE

## Summary

Round-2 review of the documents-url-column plan. All three critical findings and the two high-severity findings from round 1 are addressed in the updated plan. One low-severity finding (R1-L1) is intentionally deferred with acceptable rationale. One new warning added.

## Prior Findings Status

| ID | Title | Verdict | Evidence |
|----|-------|---------|----------|
| R1-C1 | Legacy dedup fallback misses `original_link` rows | FIXED | Phase 2 step 6 now has three-clause OR covering `Document.url`, `source_meta["url"]`, and `source_meta["original_link"]`. README.md line 138–144. |
| R1-C2 | `process_url_document` split-session: `doc.url` must go in block 2 | FIXED | Phase 1 step 3 explicitly states block 2 placement alongside `doc.raw_content`. README.md line 93. |
| R1-H1 | `reprocess_document` never sets `doc.url` | FIXED | Phase 1 step 5 added with `doc.url = _url_from_meta(doc.source_meta or {})` before pipeline call; test case added. README.md lines 94–95, 121. |
| R1-H2 | RSS full-fetch redirect nuance undocumented | FIXED | Risk audit section and `_url_from_meta` docstring now cover this. README.md lines 99–103, 187. |
| R1-M1 | Inbox path ad-hoc extraction duplicates `_url_from_meta` | FIXED | Phase 2 step 5 now imports and calls `_url_from_meta` from `ingest/service.py`. README.md line 134. |
| R1-M2 | Dedup OR clause NULL safety | FIXED | Plan now explicitly notes the `if url:` guard requirement. README.md line 145. |
| R1-L1 | `retitle_documents` should prefer `Document.url` column | NOT_FIXED (deferred) | Deferred with rationale: existing `source_meta["url"]` path still works; non-blocking. Acceptable. |
| R1-L2 | Mock rssArticle fixture missing `url` field | FIXED | Phase 3 step 3 explicitly moves `https://example.com/hybrid-rag` from `source_meta.link` to `url`. README.md line 169. |

## Critical Issues

No critical issues found.

## Warnings (should fix)

**R2-W1: Circular import risk when `inbox.py` imports `_url_from_meta` from `ingest/service.py`**

`ingest/service.py` has a heavy import footprint (acquire_url, docling pipeline, etc.). Phase 2 step 5 plans to import `_url_from_meta` into `api/routers/inbox.py` from there. If `ingest/service.py` imports anything from `hermione.api.*` (directly or transitively), this creates a circular import at module load time.

The plan already calls out the escape hatch: "import from `ingest/service.py` or move to a shared util." That's the right instinct. Make it an explicit implementation step: verify the import compiles before shipping, and extract `_url_from_meta` to `hermione.ingest.utils` (or a shared util module) if the circular import fires.

## Suggestions

None.

## What's Good

- The `_url_from_meta` helper is well-specified: whitespace stripping, scheme validation, and explicit priority order. The docstring in the plan is production-quality.
- The fix for C2 (block 2 placement) is unambiguous — naming the exact lines (447–449) leaves no room for misplacement.
- The three-clause OR in the dedup query (R1-C1 fix) is correct and the `if url:` guard is now explicitly called out, addressing the NULL-safety concern (R1-M2) at the same time.
- Deferring SSRF and dedup-hijack concerns with explicit rationale is the right call for a single-user local-first system.

# Round 2 Tester Review — documents-url-column

## Verdict: APPROVE

All 9 round-1 findings are fixed in the updated plan. One new LOW finding noted below.

---

## Round-1 Finding Verdicts

### EC-1 — Null-url wildcard match in stream dedup
**FIXED.**
Phase 2 step 6 now explicitly states the `OR Document.url == url` clause "MUST remain inside the `if url:` guard to prevent `url IS NULL` matching all null-url documents." The language is unambiguous.

### EC-2 — process_url_document does not set doc.url
**FIXED.**
Phase 1 step 3 explicitly places `doc.url = url` in block 2 alongside `doc.raw_content = acquired.raw_bytes` (lines 447–449).

### EC-3 — Whitespace-only URL stored
**FIXED.**
The `_url_from_meta` helper in Phase 1 strips values and requires `http://` or `https://` scheme, blocking whitespace, relative paths, and `javascript:` URIs. Four unit tests mandated.

### EC-4 — reprocess_document never sets doc.url
**FIXED.**
Phase 1 step 5 adds `doc.url = _url_from_meta(doc.source_meta or {})` to the generic `reprocess_document` path before the pipeline call.

### EC-5 — InboxDocumentModel missing url field
**FIXED.**
Phase 2 step 2 adds `url: str | None = None` to `InboxDocumentModel`. Phase 2 step 5 wires `_url_from_meta(item.source_meta or {})` in the inbox router, covering all three fallback keys including pre-migration rows.

### EC-6 — Migration backfill with source_meta IS NULL
**N/A (confirmed non-issue in round 1).** Still N/A.

### EC-7 — RSS original_link meta key collision
**N/A (confirmed non-issue in round 1).** `_url_from_meta` handles both keys in priority order.

### EC-8 — ingest_and_process silently stores url=NULL if kwarg omitted
**FIXED.**
Phase 1 step 1 explicitly adds the kwarg; TDD plan requires a RED test before implementation.

### EC-9 — RSS fallback documents show no URL in frontend until Phase 3
**FIXED.**
Phase 3 step 2 switches `ItemDetailPane.tsx` to `doc.url`. Phase 3 step 3 moves the mock fixture value from `source_meta.link` into `url`. Frontend scheme guard (`/^https?:\/\//.test(doc.url)`) also added.

---

## New Findings

### NEW-1 — Migration backfill does not filter non-http URLs (LOW)

**Trigger:** A pre-existing document has `source_meta->>'url'` set to a relative path (e.g., `/articles/42`) or a non-http scheme (e.g., `feed://example.com`). This can arrive from early ingest code that stored whatever the feed entry declared.

**What happens:** The Phase 0 migration runs:
```sql
update documents set url = coalesce(source_meta->>'url', source_meta->>'original_link', source_meta->>'link')
```
This stores the value verbatim — no scheme check. After migration, `doc.url` contains a non-http value. Phase 1's `_url_from_meta` helper would reject this value, so new ingests are safe, but backfilled rows are inconsistent.

**Impact:** The frontend `ItemDetailPane.tsx` guard (`/^https?:\/\//.test(doc.url)`) will catch this at render time and not display a broken link. Silent data inconsistency only; no crash or security issue in the single-user context.

**Fix:** Add a scheme filter to the backfill UPDATE:
```sql
update documents
set url = coalesce(
    case when source_meta->>'url' like 'http%' then source_meta->>'url' end,
    case when source_meta->>'original_link' like 'http%' then source_meta->>'original_link' end,
    case when source_meta->>'link' like 'http%' then source_meta->>'link' end
)
```
Or equivalently apply a `WHERE` that checks the value starts with `http`.

**Severity rationale:** LOW — single-user system, frontend already guards at render, no security boundary crossed. But worth noting since the rest of the plan goes to some effort to keep non-http values out of the column.

---

## Summary

| Finding | Round-1 Severity | Round-2 Verdict |
|---|---|---|
| EC-1 | CRITICAL | FIXED |
| EC-2 | CRITICAL | FIXED |
| EC-3 | HIGH | FIXED |
| EC-4 | HIGH | FIXED |
| EC-5 | HIGH | FIXED |
| EC-6 | LOW | N/A (non-issue) |
| EC-7 | LOW | N/A (non-issue) |
| EC-8 | MEDIUM | FIXED |
| EC-9 | MEDIUM | FIXED |
| NEW-1 | LOW | New finding |

No CRITICAL or HIGH issues remain. The plan is ready to implement.

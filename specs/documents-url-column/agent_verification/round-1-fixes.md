# Round 1 Fixes

## Findings addressed

### C1 (architect) — Legacy dedup fallback misses `original_link` rows
**Fix in plan:** Phase 2, step 6: The legacy fallback OR clause now also checks `Document.source_meta["original_link"].as_string() == url`. Both `url` and `original_link` are covered. The `if url:` guard already coalesces both keys so `url` will always be the `original_link` value for RSS fallback items, matching correctly.

Updated dedup query:
```python
select(Document.id).where(
    or_(
        Document.url == url,
        Document.source_meta["url"].as_string() == url,
        Document.source_meta["original_link"].as_string() == url,
    )
)
```

### C2 (architect) / EC-2 (tester) — `process_url_document` session ambiguity
**Fix in plan:** Explicitly stated that `doc.url = url` goes in **block 2** of `process_url_document` (alongside `doc.raw_content = acquired.raw_bytes`, lines 447–449), not in block 1. This ensures `url` is committed in the same transaction as the pipeline run.

### H1 (architect) / EC-4 (tester) — `reprocess_document` never sets `doc.url`
**Fix in plan:** Phase 1 scope expanded to include `reprocess_document`: add `doc.url = _url_from_meta(doc.source_meta or {})` before the pipeline call. Added test: seed doc with `url=None`, `source_meta={"url": "https://..."}`, call `reprocess_document`, assert `doc.url` is set.

### EC-1 (tester) — Null-url wildcard match in stream dedup
**Fix in plan:** Made explicit: the `OR Document.url == url` clause MUST be inside the `if url:` block (which already exists). Added test in missing-tests list.

### EC-3 (tester) — Whitespace-only URL stored
**Fix in plan:** `_url_from_meta` strips values:
```python
def _url_from_meta(meta: dict) -> str | None:
    for key in ("url", "original_link", "link"):
        val = (meta.get(key) or "").strip()
        if val and val.startswith(("http://", "https://")):
            return val
    return None
```
This also addresses threat-modeler MEDIUM (relative URLs) and HIGH #2 (`javascript:` URLs) by requiring `http://` or `https://` scheme.

### EC-5 (tester) / H2 (architect) — `InboxDocumentModel` missing `url`; ad-hoc extraction
**Fix in plan:** `InboxDocumentModel` gets `url: str | None = None`. The inbox router's `_to_inbox_item` calls `_url_from_meta(item.source_meta or {})` (same helper, imported from `ingest/service.py` or moved to a shared util). All three fallback keys covered consistently.

### Threat-modeler HIGH #2 — `javascript:` URL rendering in frontend
**Fix in plan:** The scheme restriction in `_url_from_meta` (fix above) blocks `javascript:` URLs at the backend. Frontend `ItemDetailPane.tsx` also checks `sourceUrl.startsWith("http")` before assigning the href.

## Findings deferred with rationale

### Threat-modeler HIGH #1 — SSRF guard missing from `acquire_url`
**Deferred.** This predates this change; `acquire_url` has never had SSRF protection. Adding it is correct but out of scope for this feature. Filed as a follow-up.

### Threat-modeler MEDIUM — Dedup hijack via attacker-controlled URL
**Deferred.** The `source_meta["url"]` check already did this; the `Document.url` column version behaves identically. No regression introduced. Logged as a known design limitation of the single-user local-first context.

### L1 (architect) — `retitle_documents` should prefer `Document.url` column
**Deferred.** Non-blocking; `source_meta["url"]` still present and `retitle_documents` is a utility function. Follow-up.

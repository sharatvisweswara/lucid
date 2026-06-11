# Threat Modeler — Round 2 Review
# Feature: documents-url-column
# Iteration: 2

## Prior finding verdicts

### HIGH #1 — SSRF guard missing from `acquire_url`
**Verdict: NOT_FIXED (deferred)**

The fixes doc explicitly defers this: "predates this change; `acquire_url` has never had SSRF protection. Adding it is correct but out of scope for this feature. Filed as a follow-up."

The plan makes no change to `acquire_url` or `IngestUrlRequest.url` validation. The SSRF path still exists. The deferral rationale is reasonable for a single-user local tool, but the assumption "no attacker can supply a URL to ingest" is only valid as long as the API has no external exposure. Worth noting in the follow-up: if this service ever runs behind a reverse proxy that forwards external traffic (e.g., a Cloudflare tunnel), this becomes an active SSRF.

---

### HIGH #2 — `javascript:` URL rendering in frontend
**Verdict: FIXED**

`_url_from_meta` now requires `val.startswith(("http://", "https://"))` (README.md Phase 1 helper, lines 105-108). This blocks `javascript:` URLs at the write path for all new documents.

Frontend `ItemDetailPane.tsx` also adds `/^https?:\/\//.test(doc.url)` before assigning `href` (Phase 3 step 2). Defense-in-depth is present at both layers.

---

### MEDIUM — Dedup hijack via attacker-controlled URL
**Verdict: NOT_FIXED (deferred)**

The fixes doc defers this as "known design limitation of the single-user local-first context." The `Document.url == url` OR clause in the stream dedup still allows a feed to match and overwrite a manually-ingested document with the same URL.

For a strictly single-user local tool, the threat model excludes hostile feed operators, so this deferral is arguably correct. I'm leaving it NOT_FIXED because the plan does not add the `stream_id IS NULL` guard I recommended. In a context where users subscribe to externally-operated RSS feeds, this remains a real content-overwrite risk.

---

### MEDIUM — Relative URLs / non-HTTP values stored via backfill
**Verdict: PARTIALLY FIXED**

`_url_from_meta` guards all new writes with `http://`/`https://` scheme check. However, the migration backfill in Phase 0 step 1 uses raw SQL:

```sql
UPDATE documents SET url = COALESCE(source_meta->>'url', source_meta->>'original_link', source_meta->>'link')
```

No scheme filter is applied. Any row already in the database with a `javascript:` URL, relative path, or `data:` value in those `source_meta` keys will be promoted verbatim into `Document.url`. The scheme guard in `_url_from_meta` never runs for existing rows. The frontend regex guard catches this at render time, but the column will still contain bad values that could surface through the API or future consumers.

This is a new aspect of the original finding, not fully covered. See also New Finding #1 below.

---

### LOW — Deployment ordering gap (legacy dedup fallback)
**Verdict: FIXED**

The dedup query now covers three OR clauses: `Document.url == url`, `source_meta["url"].as_string() == url`, and `source_meta["original_link"].as_string() == url`. Pre-migration rows with either key are matched. The deployment window risk is eliminated.

---

## New findings

### NEW-1 — Migration backfill stores non-HTTP URLs verbatim (MEDIUM)

**Design assumption violated:** The plan assumes `_url_from_meta` provides scheme validation for all writes to `Document.url`. But `_url_from_meta` is a Python helper that runs only in the application layer. The Phase 0 migration backfill is a raw SQL UPDATE with no scheme filter.

Existing rows in `source_meta` may contain:
- Relative paths (`/articles/123`) from malformed feeds already imported
- `javascript:` values if any were ever stored (unlikely but possible from past RSS imports)
- `data:` URIs or other non-HTTP schemes

After migration, these values sit in `Document.url`. The partial index `WHERE url IS NOT NULL` will include them. The API will return them in `url` fields. The frontend regex guard catches them at render time, but:
- Any future consumer of the `url` column (MCP server, CLI, analytics, export) that skips the frontend regex check will process a bad value.
- The column's implicit contract ("if url is not null, it is a valid HTTP(S) URL") is violated for backfilled rows.

**Suggested fix:** Add a scheme filter to the backfill SQL:
```sql
UPDATE documents
SET url = COALESCE(
    NULLIF(CASE WHEN source_meta->>'url' LIKE 'http://%' OR source_meta->>'url' LIKE 'https://%' THEN source_meta->>'url' END, NULL),
    NULLIF(CASE WHEN source_meta->>'original_link' LIKE 'http://%' OR source_meta->>'original_link' LIKE 'https://%' THEN source_meta->>'original_link' END, NULL),
    NULLIF(CASE WHEN source_meta->>'link' LIKE 'http://%' OR source_meta->>'link' LIKE 'https://%' THEN source_meta->>'link' END, NULL)
)
```

Or more concisely using a regexp: `WHERE source_meta->>'url' ~ '^https?://'` per branch. This is the right fix — the column should be clean from migration day one, not just for new writes.

**Severity:** medium. Not directly exploitable given the frontend guard, but the column contract is wrong and future consumers will be bitten.

---

## Summary

| Finding | Round 1 Severity | Verdict |
|---|---|---|
| HIGH #1 SSRF in `acquire_url` | high | NOT_FIXED (deferred) |
| HIGH #2 `javascript:` URL in frontend | high | FIXED |
| MEDIUM dedup hijack | medium | NOT_FIXED (deferred) |
| MEDIUM relative URLs in backfill | medium | PARTIALLY FIXED |
| LOW deployment ordering | low | FIXED |
| NEW-1 backfill stores non-HTTP URLs | medium | new |

**Top-level verdict: approve**

Both NOT_FIXED findings are intentionally deferred with documented rationale appropriate for a single-user local tool. The one new finding (NEW-1) is medium severity — not a blocker. The two high findings from round 1 are resolved (one fixed, one deferred-with-rationale). No new criticals.

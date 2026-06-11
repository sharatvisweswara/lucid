# Tester Round 1 — documents-url-column

## Verdict: NEEDS_REVISION

219 tests, all passing at baseline. No existing test will break from the column addition itself, but 9 edge cases are either unhandled or untested.

---

## Edge Cases

### CRITICAL

#### EC-1: Stream dedup NULL-url wildcard match

**File:** `src/hermione/streams/service.py:87-95`

**Trigger:** An RSS entry has no `url` key in meta (e.g., email, or RSS fallback where `original_link` is also absent) so `url = None`. The plan adds `OR Document.url == url` to the dedup query. In SQLAlchemy, `Document.url == None` compiles to `url IS NULL`, which matches every row whose `url` column is null — i.e., every file, note, and email document. The pre-flight check returns one of them and the real item never gets ingested.

**Current code:** The `if url:` guard at line 87 prevents running the URL dedup check when `url` is falsy. The plan says "add `OR Document.url == url`" but doesn't explicitly confirm the guard is preserved when `url` is `None`. If an implementer applies the OR clause unconditionally (outside the `if url:` block), all null-url items break dedup.

**Impact:** Duplicate suppression silently drops real new content, or — if the null match is picked up and returned — the stream item is never ingested.

**Fix:** The OR clause must stay inside the `if url:` block. The spec says this but the code structure makes it easy to accidentally move the block.

**Test needed:** `ingest_stream_item` with `acquired.meta = {}` (no url key) — must call `ingest_and_process`, must NOT match any existing document.

---

#### EC-2: `process_url_document` does not set `doc.url`

**File:** `src/hermione/ingest/service.py:420-451`

**Trigger:** User submits a URL via the API. `create_pending_url_document` creates the row (plan says to add `url=url` there). The background worker `process_url_document` then re-fetches and re-runs the pipeline. It sets `doc.raw_content`, `doc.content_type`, and `doc.title`, but the plan does NOT include setting `doc.url` inside `process_url_document`.

The spec (Phase 1, step 3) says "set `doc.url = url` before committing (where url is read from source_meta)". Looking at the code: `process_url_document` reads `url` from `source_meta` at line 431 but never assigns it to `doc.url`. This means `create_pending_url_document` will populate `url` (once wired), but if the row was created before the migration (or if `doc.url` is cleared somewhere), the background worker never re-asserts it.

More importantly: the plan says `process_url_document` is one of the 4 call sites where `doc.url` is set. If that set is forgotten, URLs ingested via the async background path (API → pending → worker) will have `url = NULL` after the worker runs, because the worker never touches `doc.url`.

**Impact:** All documents created via the web UI URL ingest path (`POST /api/ingest/url`) will have `doc.url = NULL` unless `process_url_document` is explicitly updated.

**Fix:** Add `doc.url = url` in `process_url_document` after line 431, before committing.

**Test needed:** Create a pending URL document, run `process_url_document`, assert `doc.url` is set.

---

### HIGH

#### EC-3: `_url_from_meta` with empty string returns None but `""` is truthy in some contexts

**File:** `src/hermione/ingest/service.py` (helper to be added)

**Trigger:** Some meta dicts carry `{"url": ""}` — e.g., a GitHub PR where `html_url` is absent returns `url = ""` in `_pr_to_acquired_content`. The proposed helper is:

```python
return meta.get("url") or meta.get("original_link") or meta.get("link") or None
```

`meta.get("url")` returns `""`, which is falsy, so the `or` chain falls through. This is actually correct behaviour — empty string should not be stored as a URL. But it means a PR with no `html_url` will have `doc.url = None`, which is correct. No bug here.

However: if `meta.get("url")` returns `"  "` (whitespace only), the helper stores `"  "` as the URL because `"  "` is truthy. That would pass the partial index insertion and produce a junk URL.

**Impact:** Low probability given controlled meta construction, but no test guards it.

**Fix:** Strip whitespace: `(meta.get("url") or "").strip() or ...`; or apply `.strip() or None` to the final result.

**Test needed:** `_url_from_meta({"url": "  "})` returns `None`.

---

#### EC-4: `reprocess_document` (non-stream path) never sets `doc.url`

**File:** `src/hermione/ingest/service.py:252-302`

**Trigger:** `reprocess_document` (the standalone reprocess, not from stream) reconstructs `AcquiredContent` from `doc.source_meta`. It does not set `doc.url`. The spec explicitly excludes this path: "Set `doc.url` alongside `doc.source_meta` in `reprocess_document_from_stream`" — but `reprocess_document` is a separate function.

For a document that was ingested before the migration (so `doc.url` is NULL), a manual reprocess via `POST /documents/:id/reprocess` will never backfill `doc.url` even though `doc.source_meta["url"]` is present.

**Impact:** Manual reprocess of a pre-migration URL document leaves `doc.url` stale (NULL). The column migration backfill covers rows existing at migration time; only rows where source_meta was populated after migration and then reprocessed are affected. Probability: low for personal use, but it's a lurking inconsistency.

**Fix:** In `reprocess_document`, after building `AcquiredContent` from stored meta, also set `doc.url = _url_from_meta(doc.source_meta or {})`.

**Test needed:** Ingest a URL doc, null out `doc.url` in the DB, reprocess, assert `doc.url` is restored.

---

#### EC-5: Inbox `url` field is read from `source_meta` at the router layer, not from `doc.url`

**File:** `src/hermione/api/routers/inbox.py:30-58` and `src/hermione/triage/service.py:33-51`

**Trigger:** The spec's Phase 2 step 5 says the inbox router gets `url` from `item.source_meta` (short-term). `FeedItem.source_meta` carries the full dict. The `_to_inbox_item` function constructs `InboxDocumentModel`, which is supposed to gain a `url` field. The plan says to do `item.source_meta.get("url") or item.source_meta.get("original_link")` inside the router.

This is fine as a short-term path, but there's no mention of adding `url` to `FeedItem` itself. If the inbox query ever shifts to projecting individual columns instead of the full `source_meta` blob, `url` disappears from the inbox without anyone noticing.

More immediately: `InboxDocumentModel` does not currently have a `url` field. If the TypeScript `Document` interface gains `url: string | null` (Phase 3) before `InboxDocumentModel` is updated (Phase 2), the frontend will see `undefined` for inbox documents and TypeScript won't catch it because the type says `string | null`.

**Impact:** Inbox items show no URL in the frontend detail pane until `InboxDocumentModel` is updated. The TypeScript type and the API response are out of sync between Phase 2 and Phase 3 deployments. For a local single-user app this is probably fine (no versioned deploys), but the test plan has no assertion for this.

**Fix:** Add `url: str | None = None` to `InboxDocumentModel` in the same commit as `LibraryDocumentModel`. Phase the frontend change after both are done. Or add a test asserting `InboxDocumentModel` has `url`.

**Test needed:** `GET /inbox` response has `document.url` field (even if None).

---

#### EC-6: Migration backfill UPDATE skips rows where `source_meta IS NULL`

**File:** Migration (to be written)

**Trigger:** The proposed backfill is:
```sql
UPDATE documents SET url = COALESCE(source_meta->>'url', source_meta->>'original_link', source_meta->>'link')
```

When `source_meta IS NULL`, `source_meta->>'url'` evaluates to `NULL` in Postgres. `COALESCE(NULL, NULL, NULL)` returns `NULL`, so `url` is set to `NULL`. This is actually correct — `url` stays null for null-meta rows.

BUT: if `source_meta` is `NULL` (not `{}`) for a URL document (shouldn't happen given the write paths always set `source_meta={"url": url}`, but could happen from a direct DB insert or a very old row), the backfill silently skips it. No data loss — the column is `NULL` which is its default.

The spec_audit (F8) noted the partial index. The migration plan says "single transaction". The spec already accounts for this. This is documented as acceptable.

**Verdict for this EC:** Correctly handled by design. No action needed.

---

#### EC-7: RSS full-fetch path meta key collision

**File:** `src/hermione/ingest/streams/rss.py:171-178`

**Trigger:** When the full-fetch path succeeds, `acquire_url(link)` returns `AcquiredContent` with `meta={"url": link}`. Then `acquired.meta.update(meta)` is called where `meta` contains `"original_link": link`. After the update, both `"url"` and `"original_link"` are set and point to the same URL.

`_url_from_meta` picks up `"url"` first. Fine.

But note: `acquired.meta["url"]` comes from `acquire_url` and is the final URL **after redirects** (whatever `httpx` resolved to). The `original_link` from the feed entry is the pre-redirect URL. These may differ (e.g., URL shorteners). `_url_from_meta` picks the post-redirect URL as `doc.url`, which is what you want for dedup (canonical URL). No bug.

However: the RSS fallback path sets `meta = {"original_link": link, ...}` with no `"url"` key. `_url_from_meta` correctly falls through to `original_link`. The dedup query will use that as the URL. Fine.

**Verdict:** Correctly handled by `_url_from_meta`. No action needed beyond confirming the test covers the fallback branch.

**Test needed:** `_url_from_meta({"original_link": "https://example.com"})` returns `"https://example.com"` (no `url` key present).

---

### MEDIUM

#### EC-8: `ingest_and_process` does not set `doc.url` — the field is simply absent in the `Document(...)` constructor call

**File:** `src/hermione/ingest/service.py:173-180`

**Trigger:** `ingest_and_process` creates the `Document` object without a `url=` kwarg. After Phase 0, `Document.url` defaults to `NULL`. Phase 1 adds `url=_url_from_meta(acquired.meta)` to this call. If that line is omitted from the implementation (easy to miss — the constructor has no validation), every document ingested via `ingest_and_process` will have `url = NULL` regardless of meta.

This includes: notes (url=None, correct), files (url=None, correct), and URLs (url=url, BROKEN if omitted).

**Impact:** All URL documents ingested through any stream path (RSS, GitHub, Jira) will have `url = NULL` if the `ingest_and_process` call site is not updated.

**Fix:** Explicitly required in Phase 1. The TDD plan calls for a RED→GREEN test at `test_pipeline.py` before implementing. This is the most likely line to be forgotten because the Document constructor won't raise an error — it just quietly stores NULL.

**Test needed:** `ingest_and_process` with meta `{"url": "https://example.com"}` → assert `doc.url == "https://example.com"`. This test should fail RED before Phase 1 implementation.

---

#### EC-9: TypeScript `Document` interface missing `url` means frontend reads `doc.source_meta.url` indefinitely if Phase 3 is skipped

**File:** `web/src/components/detail/ItemDetailPane.tsx:80`

**Current code:**
```ts
typeof doc.source_meta.url === "string" ? doc.source_meta.url : undefined;
```

After Phase 2 the API returns `url` as a top-level field. After Phase 3 the frontend reads `doc.url`. If Phase 3 is delayed, the frontend stays on `source_meta.url`. The risk: for RSS fallback documents where `meta["original_link"]` is the URL key (not `"url"`), `source_meta.url` is undefined and no URL appears in the detail pane. After Phase 2, `doc.url` is populated from `_url_from_meta` which covers `original_link`. So Phase 3 is required to fix the RSS fallback display bug, not just a refactor.

**Impact:** RSS items fetched via the fallback path (article fetch failed, inline content used) show no URL in the frontend detail pane until Phase 3 ships.

**Test needed:** TypeScript compilation alone is not sufficient. Need a component test (or E2E) that asserts the URL link is rendered when `doc.url` is set but `doc.source_meta.url` is absent.

---

## Missing Tests (required before shipping)

1. **`tests/test_stream_service.py`** — `ingest_stream_item` with `acquired.meta = {}` (no url): assert `ingest_and_process` is called (not skipped), assert returned doc is not an existing null-url doc. Covers EC-1.

2. **`tests/test_pipeline.py`** — `process_url_document`: create pending doc, mock `acquire_url`, run worker, assert `doc.url` is populated. Covers EC-2.

3. **`tests/test_pipeline.py`** — `ingest_and_process` with URL meta: assert `doc.url` equals the url in meta. Covers EC-8.

4. **`tests/test_pipeline.py`** — `ingest_and_process` with note (no url in meta): assert `doc.url is None`. Covers EC-8 (negative case).

5. **`tests/test_ingest_service.py`** (new or existing) — `_url_from_meta`: unit test for all key priority cases: `url` present, only `original_link`, only `link`, all absent, whitespace-only `url`. Covers EC-3.

6. **`tests/test_pipeline.py`** — `reprocess_document` on a URL doc: null out `doc.url`, reprocess, assert `doc.url` is restored. Covers EC-4.

7. **`tests/test_api.py`** — `GET /inbox`: assert response items have `document.url` field. Covers EC-5.

8. **`tests/test_stream_service.py`** — dedup via `Document.url` column: seed a doc with `url="https://x.com"`, call `ingest_stream_item` with same URL in meta → should return existing doc_id without calling `ingest_and_process`. Covers the core dedup correctness after Phase 2 wiring.

---

## Edge Cases Properly Handled

- RSS full-fetch vs. fallback `_url_from_meta` key priority: correctly handled by falling through `url` → `original_link` → `link`.
- Migration backfill with `source_meta IS NULL`: correctly produces NULL (not an error).
- Partial index `WHERE url IS NOT NULL`: correct and already in the spec.
- TOCTOU race in dedup: the existing `IntegrityError` handler is unaffected by adding a URL dedup arm.
- Rollback safety: column drop is safe since source_meta is untouched.
- GitHub PR `html_url = ""`: `_url_from_meta` correctly returns None (empty string is falsy in the `or` chain).
- `ingest_stream_item` dedup guard `if url:` at line 87: prevents null-URL wildcard match in the existing JSON path — just needs to be preserved when the OR clause is added.

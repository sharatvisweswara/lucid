# documents-url-column — Master Plan

## Context

Every document that originated from a URL has that URL buried in `source_meta` under inconsistent keys (`url`, `original_link`, `link`). This makes reliable URL lookups — for stream dedup, frontend rendering, and future features — fragile. Promoting `url` to a first-class column makes it queryable with a proper index, type-safe in the API, and unambiguous in the frontend.

Success: the `url` column is populated for all new documents; existing rows are backfilled; the stream dedup check uses the column; the frontend reads `doc.url` instead of `doc.source_meta.url`.

## Scope

**In:**
- Alembic migration: add column, backfill from JSON, add partial index
- SQLAlchemy `Document` model: new mapped column
- `ingest/service.py`: set `url` in `ingest_and_process`, `create_pending_url_document`, `process_url_document`, `reprocess_document_from_stream`
- `ingest/streams/rss.py`: `acquire_rss_entry` already puts `url` in meta via `acquire_url`; no change needed — the URL key is already `"url"` when full-fetch succeeds, `"original_link"` when fallback. The ingest path picks it up from `AcquiredContent.meta`.
- `ingest/streams/github.py`: `_pr_to_acquired_content` already puts `"url"` in meta — covered by general ingest path
- `ingest/streams/jira.py`: `_issue_to_acquired_content` already puts `"url"` in meta — covered by general ingest path
- `docs/service.py`: `LibraryRow`, `DocumentDetail` dataclasses + query functions
- `api/schemas.py`: `LibraryDocumentModel`, `DocumentDetailModel`, `InboxDocumentModel`
- `api/routers/library.py`, `documents.py`, `inbox.py`: pass `url` when constructing models
- `streams/service.py`: add `OR Document.url == url` to dedup query
- `web/src/data/types.ts`: add `url: string | null` to `Document` interface
- `web/src/components/detail/ItemDetailPane.tsx`: read `doc.url` instead of `doc.source_meta.url`
- `web/src/data/mock/fixtures/index.ts`: add `url` to mock documents
- `web/src/data/mock/client.ts`: add `url` when assembling mock Document objects

**Out (explicitly):**
- `update_document_source_meta` — deferred; URL doesn't change for stream items
- Dropping `source_meta` URL keys — deferred cleanup
- `SearchResultModel` / `EntityDocumentModel` — don't carry the full Document shape; leave them
- Adding URL to MCP server responses

## Architecture

```
Ingest paths → AcquiredContent.meta["url"] or meta["original_link"] or meta["link"]
                     |
                     v
          ingest_and_process()  ─────────────────────────────────────────►  Document.url
          create_pending_url_document()  ──────────────────────────────►  Document.url
          reprocess_document_from_stream()  ────────────────────────────►  Document.url

Stream dedup check (streams/service.py):
  WHERE Document.url == :url   ← new, uses index
  OR Document.source_meta["url"] == :url   ← legacy fallback for pre-migration rows

API layer:
  docs/service.py  (LibraryRow, DocumentDetail)
        ↓
  api/schemas.py   (LibraryDocumentModel, DocumentDetailModel, InboxDocumentModel)
        ↓
  Frontend: Document.url  (not source_meta.url)
```

## Phases

### Phase 0 — Schema + model

**Goal:** Add column to DB and ORM model only. No application behaviour changes.

**Steps:**
1. Write migration `<hash>_add_url_column_to_documents.py`
   - `add_column documents url TEXT NULL`
   - Backfill with scheme filter to match `_url_from_meta` semantics:
     ```sql
     update documents set url = (
         case
             when source_meta->>'url' like 'http://%' or source_meta->>'url' like 'https://%'
                 then source_meta->>'url'
             when source_meta->>'original_link' like 'http://%' or source_meta->>'original_link' like 'https://%'
                 then source_meta->>'original_link'
             when source_meta->>'link' like 'http://%' or source_meta->>'link' like 'https://%'
                 then source_meta->>'link'
             else null
         end
     ) where source_meta is not null
     ```
   - `CREATE INDEX ix_documents_url ON documents(url) WHERE url IS NOT NULL`
   - Downgrade: drop index, drop column
2. Add `url: Mapped[str | None] = mapped_column(Text, nullable=True)` to `Document` in `models/knowledge.py`

**Files modified:**
- `migrations/versions/<hash>_add_url_column_to_documents.py` (new)
- `src/hermione/models/knowledge.py`

**Tests:**
- `tests/test_pipeline.py` — assert `Document.url` is accessible (model test)
- The migration itself is verified by running `task migrate` against a live DB (done at end)

**Verification:**
- `alembic upgrade head` succeeds
- `alembic downgrade -1` succeeds
- `Document` ORM model has `url` attribute

**Rollback:**
- `alembic downgrade -1` — drops column and index, no data risk

### Phase 1 — Ingest wiring

**Goal:** All new documents get `url` set at creation time.

**Steps:**
1. `ingest_and_process`: extract url from `acquired.meta` and pass to `Document(..., url=...)`
2. `create_pending_url_document`: pass `url=url` to `Document(...)`
3. `process_url_document`: set `doc.url = url` in **block 2** (alongside `doc.raw_content = acquired.raw_bytes` lines 447–449), not in block 1. Block 2 is where all field updates and the pipeline run happen.
4. `reprocess_document_from_stream`: set `doc.url = _url_from_meta(acquired.meta)` alongside other field updates
5. `reprocess_document` (generic API reprocess): add `doc.url = _url_from_meta(doc.source_meta or {})` before the pipeline call

Helper function `_url_from_meta(meta: dict) -> str | None`:
```python
def _url_from_meta(meta: dict) -> str | None:
    """Extract a canonical URL from an AcquiredContent meta dict.

    Checks keys in priority order (url, original_link, link).
    Strips whitespace and requires http(s) scheme — filters out relative
    paths, javascript: URLs, and other non-HTTP values.
    """
    for key in ("url", "original_link", "link"):
        val = (meta.get(key) or "").strip()
        if val and val.startswith(("http://", "https://")):
            return val
    return None
```

**Files modified:**
- `src/hermione/ingest/service.py`

**Tests:**
- Unit test `_url_from_meta`: whitespace input, `javascript:` URL, relative path, missing keys, priority order
- `tests/test_pipeline.py` — `ingest_and_process` with `meta={"url": "https://..."}`: assert `doc.url` set
- `tests/test_pipeline.py` — `ingest_and_process` with note meta: assert `doc.url is None`
- `tests/test_pipeline.py` — `create_pending_url_document` produces doc with `url` set
- `tests/test_pipeline.py` — `process_url_document` on pending doc: assert `doc.url` set after worker (mock `acquire_url`)
- `tests/test_pipeline.py` — `reprocess_document` with `url=None, source_meta={"url": "https://..."}`: assert `doc.url` set after reprocess

**Rollback:** Revert commit — column is still null, no data risk.

### Phase 2 — Service layer + API + stream dedup

**Goal:** Thread `url` through service dataclasses → API schemas → routers; fix stream dedup.

**Steps:**
1. `docs/service.py`: add `url: str | None = None` to `LibraryRow` and `DocumentDetail`; populate in `get_document`, `query_library`, `query_processing_queue`
2. `api/schemas.py`: add `url: str | None = None` to `LibraryDocumentModel`, `DocumentDetailModel`, `InboxDocumentModel`
3. `api/routers/library.py`: pass `url=r.url` in `LibraryDocumentModel(...)`
4. `api/routers/documents.py`: pass `url=doc.url` in `_doc_model`
5. `api/routers/inbox.py`: add `url` to `InboxDocumentModel(...)` using `_url_from_meta(item.source_meta or {})` — import the helper from `ingest/service.py` (covers all three keys including `link`). This covers pre-migration rows too.
6. `streams/service.py`: in `ingest_stream_item`, change the URL dedup query to (inside the `if url:` block):
   ```python
   select(Document.id).where(
       or_(
           Document.url == url,
           Document.source_meta["url"].as_string() == url,
           Document.source_meta["original_link"].as_string() == url,
       )
   )
   ```
   The `OR Document.url == url` clause MUST remain inside the `if url:` guard to prevent `url IS NULL` matching all null-url documents.

**Files modified:**
- `src/hermione/docs/service.py`
- `src/hermione/api/schemas.py`
- `src/hermione/api/routers/library.py`
- `src/hermione/api/routers/documents.py`
- `src/hermione/api/routers/inbox.py`
- `src/hermione/streams/service.py`

**Tests:**
- `tests/test_api.py` — GET /library includes `url` field
- `tests/test_api.py` — GET /documents/:id includes `url` field
- `tests/test_stream_service.py` — dedup via `Document.url` column

**Rollback:** Revert commit.

### Phase 3 — Frontend

**Goal:** TypeScript types and components read `doc.url` first-class.

**Steps:**
1. `web/src/data/types.ts`: add `url: string | null` to `Document` interface
2. `web/src/components/detail/ItemDetailPane.tsx`: change `doc.source_meta.url` → `doc.url`; add scheme guard: `doc.url && /^https?:\/\//.test(doc.url) ? doc.url : undefined`
3. `web/src/data/mock/fixtures/index.ts`: add `url` to all relevant mock documents; move `https://example.com/hybrid-rag` out of `source_meta.link` into `url`
4. `web/src/data/mock/client.ts`: add `url: url` in `ingestUrl`, `url: null` in `ingestNote` and `ingestFile`

**Files modified:**
- `web/src/data/types.ts`
- `web/src/components/detail/ItemDetailPane.tsx`
- `web/src/data/mock/fixtures/index.ts`
- `web/src/data/mock/client.ts`

**Tests:**
- TypeScript compilation (`tsc --noEmit`) confirms no type errors

**Rollback:** Revert commit.

## Risk audit

- **F2 deferred:** `update_document_source_meta` won't update `url`. Acceptable — URL for a PR/issue doesn't change.
- **Dual dedup read:** The OR clause uses `source_meta["url"]` as a fallback. JSONB operator with `.as_string()` is how it was before; no regression.
- **RSS `original_link`:** Full-fetch path returns `AcquiredContent.meta["url"]` (set by `acquire_url`); fallback path returns `meta["original_link"]`. The `_url_from_meta` helper handles both.

## Decisions made

- Add partial index `WHERE url IS NOT NULL` — cheap, targeted, correct.
- Backfill in one UPDATE per migration best practice — single transaction.
- `_url_from_meta` helper extracted to avoid repeating the coalesce pattern across 4 call sites.
- Frontend reads `doc.url` directly; `source_meta` key usage is only in the legacy mock path for now.

## TDD plan

| Phase | Test file | What it verifies | Expected RED→GREEN |
|---|---|---|---|
| 0 | `tests/test_pipeline.py` | `Document` has `url` attribute | RED before model add |
| 1 | `tests/test_pipeline.py` | `ingest_and_process` sets `url` from meta | RED before ingest wiring |
| 1 | `tests/test_pipeline.py` | `create_pending_url_document` sets `url` | RED before ingest wiring |
| 2 | `tests/test_api.py` | `/library` and `/documents/:id` return `url` | RED before schema wiring |
| 2 | `tests/test_stream_service.py` | dedup via `url` column | RED before stream fix |

## Verification criteria

- `task migrate` succeeds on a fresh DB
- `task test` passes with zero regressions
- `tsc --noEmit` in `web/` exits 0
- A manually ingested URL document has `doc.url` populated in the library API response

# documents-url-column — Spec Audit

## What the user asked for

Add a first-class `url TEXT NULL` column to the `documents` table. Backfill it from `source_meta` keys `url`, `original_link`, `link` (in that order). Wire it through the ingest pipeline (all paths: URL, RSS, GitHub, Jira), the API schemas and routers, the stream dedup check, and the frontend types and detail pane. Leave `source_meta` keys intact for now.

## Industry standard / how others do this

- Promoted column pattern (extract JSON key to real column) is standard Postgres practice: add nullable column, backfill with a single UPDATE, update application write paths, keep the JSON key until all readers are migrated.
- Stream dedup via both real column and legacy JSON path during the transition window is the correct dual-read strategy.
- Frontend types derived from OpenAPI or hand-maintained — adding optional fields with a null default is backward compatible.

## Findings (severity-ranked)

### CRITICAL — Decisions needed before any code

No CRITICAL findings. All design choices are unambiguous from the codebase.

### HIGH — Should fix before launch

#### F1. `reprocess_document_from_stream` clears `url` on reprocess

`reprocess_document_from_stream` (ingest/service.py:239) overwrites `doc.source_meta = acquired.meta`, which may or may not carry a `url` key. It does NOT touch `doc.url`. We need to also set `doc.url = acquired.meta.get("url") or acquired.meta.get("original_link") or acquired.meta.get("link")` in that code path, otherwise a reprocess silently leaves `url` stale.

- **Recommendation:** Set `doc.url` alongside `doc.source_meta` in `reprocess_document_from_stream`.

#### F2. `update_document_source_meta` (metadata-only update) does NOT update `url`

`update_document_source_meta` fires when a stream item's metadata changes (e.g., GitHub PR description edit). It writes to `source_meta` only. If `source_meta["url"]` changes on reprocessing, the column would drift.

- **Recommendation:** Accept an optional `url` parameter in `update_document_source_meta` and include it in the SET clause when provided. All call sites (github.py, jira.py) pass the same `url` value in `source_meta`, so they can also pass it as an explicit argument.
- **Risk if deferred:** `url` column will be stale after metadata-only updates. Acceptable for MVP since URL never actually changes for a given item.
- **Decision:** Defer to follow-up (the metadata-only path is an uncommon code path and the URL won't change for a PR/issue).

### MEDIUM

#### F3. Stream dedup fix must handle `original_link` too

`streams/service.py:74` reads `acquired.meta.get("url") or acquired.meta.get("original_link")` for the dedup URL variable. But the dedup query at line 90 only checks `Document.source_meta["url"].as_string() == url`. After the migration, the `OR Document.url == url` clause covers both cases since `url` is populated from both keys.

- **Recommendation:** The proposed fix (add `OR Document.url == url`) correctly handles both `url` and `original_link` sources after migration. The dual-check keeps old (pre-migration) rows covered.

#### F4. `create_pending_url_document` also needs `url` column set

`create_pending_url_document` (ingest/service.py:357-377) creates the Document row before the background worker runs. It sets `source_meta={"url": url}` but not `doc.url = url`. The background worker `process_url_document` then runs later and does not update `url` either.

- **Recommendation:** Set `url=url` in `create_pending_url_document`. Also set it in `process_url_document` when the row is updated.

#### F5. `LibraryRow` and `DocumentDetail` dataclasses must carry `url`

The service layer dataclasses in `docs/service.py` (`LibraryRow`, `DocumentDetail`) don't have a `url` field. The API routers build these before mapping to Pydantic schemas. The `url` column value needs to pass through these dataclasses.

- **Recommendation:** Add `url: str | None = None` to both dataclasses and populate in `get_document` and `query_library`.

#### F6. `FeedItem` in triage service may also need `url`

The inbox feed (`triage/service.py`) builds `FeedItem` from `source_meta`. If the frontend's inbox items need `doc.url`, the `InboxDocumentModel` and `FeedItem` need updating too.

- **Recommendation:** Add `url` to `InboxDocumentModel`. The inbox router `_to_inbox_item` currently doesn't pass `url`; needs wiring from `FeedItem.source_meta` initially, or from a new `FeedItem.url` field.

### LOW

#### F7. Mock fixtures still read `source_meta.url` after migration

The mock client `ingestUrl` sets `source_meta: { url }` but not `url: url`. After the frontend starts reading `doc.url`, the mock needs to set both.

#### F8. No index on `documents.url`

The stream dedup check will run `WHERE documents.url = $1`. Without an index, this is a seq scan on the documents table. The table may be small (personal use), but an index is cheap and correct.

- **Recommendation:** Add a `CREATE INDEX` on `documents(url)` in the migration (partial: `WHERE url IS NOT NULL`).

## Security surface (a)

No security surface. The `url` column is a plain text field derived from user-supplied content that's already stored in `source_meta`. No auth, PII, or injection vectors introduced.

## Concurrency / race conditions (b)

The `ingest_stream_item` dedup check in `streams/service.py` has a documented TOCTOU race (the IntegrityError handler handles it). Adding `OR Document.url == url` to the URL dedup query doesn't worsen this race; it only adds a pre-flight check that may prevent a duplicate ingest.

## Failure modes (c)

The backfill `UPDATE` is a single SQL statement; if it fails mid-run the migration is not applied. Alembic wraps each migration in a transaction so a failure rolls back cleanly.

## Cost impact (d)

Zero. This is a local Postgres instance. Adding one nullable TEXT column and an index on a personal-scale table is negligible.

## Rollback safety (e)

- Migration rollback: `ALTER TABLE documents DROP COLUMN url` — fast, data-loss-free (column is derived from source_meta which isn't touched).
- No irreversible operations.

## Open questions for the user

1. [INFORMATIONAL] Should `update_document_source_meta` also update `url`? Assumption: defer to follow-up (the URL for a PR/issue never changes and is a rare code path).
2. [INFORMATIONAL] Index on `documents(url)`? Assumption: yes, add partial index `WHERE url IS NOT NULL` in migration.

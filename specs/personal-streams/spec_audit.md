# Personal Streams — Spec Audit

## What the user asked for

Add ongoing stream ingestion to hermione: RSS feeds and IMAP email. Each
subscribed source is polled on a schedule; new items flow through the existing
`ingest_and_process` pipeline unchanged. The streams machinery lives upstream of
acquire and adds four new concerns: subscription state (`streams` table), scheduling
(procrastinate periodic tasks), deduplication (`stream_id`/`external_id` on documents),
and incremental fetch (ETag/UID cursors). RSS first, then email on the same plumbing.

## Industry standard / how others do this

- Feedbin, Miniflux, NewsBlur: dedicated feed-fetch workers, per-feed state in DB,
  duplicate guard via guid/hash, conditional GET with ETag/Last-Modified.
- Email clients (Thunderbird, Claws): IMAP UID-based incremental sync, UIDVALIDITY
  sentinel to detect server renumbering, per-folder cursor.
- Background ingestion services generally: separate poll queue from processing queue
  to avoid starving I/O work behind CPU-heavy enrichment.
- Credential storage: system keyring (macOS Keychain / libsecret) rather than DB or
  env-file, with an opaque ref stored in the row.

The design in the architecture doc follows all four of these patterns correctly.

---

## Findings

### CRITICAL — Decisions needed before any code

#### F1. `ingest_and_process` returns a tuple; setting stream_id/external_id requires a second write

- **Spec said:** "Each materialized item goes through `ingest_and_process` exactly as a manually
  ingested document does." Also: "Do NOT change the existing `ingest_and_process` signature."
- **Reality:** `ingest_and_process` opens its own session and commits the document. Setting
  `stream_id`/`external_id` on that document requires either (a) a second DB write after the
  call returns, or (b) a wrapper function that calls `ingest_and_process` then patches the row.
- **Problem:** If (a) is a separate transaction and the worker crashes between commit and patch,
  the document exists but is not tagged — it will be re-ingested on the next poll because the
  dedup check (looking for stream_id + external_id) won't find it.
- **Recommendation:** Create `ingest_stream_item(acquired, source_name, stream_id, external_id)`
  that calls `ingest_and_process`, then immediately patches `stream_id`/`external_id` in a
  second transaction with `ON CONFLICT DO NOTHING` on the unique constraint. The crash window
  is small (two in-process async calls) and re-ingestion is safe (identical content, idempotent
  pipeline). Document this narrow window in the phase spec.
- **Decision required:** [INFORMATIONAL] — the wrapper approach is clearly the right path given
  the "don't change signature" constraint. Noting it because the race window needs explicit
  acknowledgement.

#### F2. Concurrent poll jobs for the same stream can create duplicate documents

- **Spec said:** Poll jobs are independent and isolated.
- **Problem:** With `concurrency > 1` on the poll queue, two poll jobs for the same stream
  could run simultaneously. Both pass the dedup check (item not yet in documents), both enqueue
  ingest jobs. The single ingest worker processes them serially — first sets stream_id/external_id,
  second passes the dedup check again (because the first completed between enqueue and ingest),
  then creates a duplicate.
- **More precisely:** The dedup check in the poll job queries documents by (stream_id, external_id).
  Until the ingest job runs and patches those columns, the dedup check returns "not seen".
- **Recommendation:** Two mitigations (both needed):
  1. `queueing_lock=f"poll:{stream_id}"` on per-stream poll tasks prevents multiple poll jobs
     for the same stream from being enqueued simultaneously.
  2. `ingest_stream_item` re-checks dedup inside the same session before patching. If the row
     was just created by a concurrent job, the unique constraint IntegrityError is caught and
     the duplicate document is deleted.
- **Decision required:** [INFORMATIONAL] — the single-worker constraint sidesteps most of this
  in practice, but the design must be correct for future scale.

---

### HIGH — Should fix before shipping

#### F3. IMAP authentication failure must disable the stream immediately

- **Spec said:** "An auth failure should disable the stream and surface a clear 're-authenticate'
  state rather than retrying a bad credential repeatedly (which can lock an account)."
- **Problem:** Without distinguishing auth errors from transient ones in code, a retry loop on a
  bad IMAP credential can trigger server-side account lockout (Gmail, Exchange both lock after
  ~10 rapid failed logins).
- **Recommendation:** Catch `aioimaplib` login failures separately. On auth failure (IMAP
  `NO [AUTHENTICATIONFAILED]` response), set `stream.enabled = False` and
  `stream.last_error = "Authentication failed — re-run mailbox add to update credentials"`.
  Do NOT increment `consecutive_failures` (it's for transient errors). The poll job then returns
  early without retrying.

#### F4. UIDVALIDITY change must reset cursor and set highest_uid to 0

- **Spec said:** "A change means the server renumbered and the cursor must reset."
- **Problem:** If the cursor is reset but `highest_uid` is not explicitly set to 0 (or cleared),
  the first post-reset `UID SEARCH UID > <highest_uid>` may return nothing or the wrong set,
  silently missing messages.
- **Recommendation:** On UIDVALIDITY change, reset the entire per-mailbox cursor entry:
  `cursor[mailbox] = {"uidvalidity": new_value, "highest_uid": 0}`. The next poll fetches
  from UID 1 upward (bounded by backfill_count on first sync). Document this in the IMAP
  adapter tests.

#### F5. `acquire_url` ETag/Last-Modified support requires the function to accept extra headers

- **Spec said:** "Send conditional headers on RSS fetch."
- **Problem:** The existing `acquire_url` constructs its own `httpx.AsyncClient` with fixed
  headers. Adding ETag/Last-Modified requires either: (a) calling `acquire_url` with a way
  to inject headers, or (b) a separate fetch path in the RSS adapter.
- **Recommendation:** The RSS acquire adapter should do its own `httpx` fetch for the feed XML
  (it needs to handle 304 and extract ETag from response headers anyway). Only fall through to
  `acquire_url` for the per-entry article fetch. This is cleaner than parameterising `acquire_url`.

#### F6. `db_seed` only seeds url/file/note sources; rss and email sources need seeding

- **Spec said:** One shared Source per stream kind (`rss`, `email`).
- **Problem:** `hermione db seed` hardcodes `("url", "file", "note")`. After the migration,
  stream items tagged with `source_name="rss"` will trigger `_get_or_create_source` inside
  `ingest_and_process`, which creates the source lazily — but only if the DB user has write
  access and the call path allows it. This is fine, but `hermione db seed` should be updated
  to include `rss` and `email` so the CLI/MCP `list_feeds` output can show source correctly.
- **Recommendation:** Add `rss` and `email` to the `db_seed` command's source list.

#### F7. Attachment ingest: raw bytes held in memory for large PDFs

- **Spec said:** "PDF and DOCX attachments are ingested as separate linked documents."
- **Problem:** Large email attachments (100 MB PDFs) are decoded from base64 into memory as
  bytes before being passed to `acquire_file`. Since `acquire_file` takes a path, attachments
  must be written to a temp file first. If this is missed, passing raw bytes will fail.
- **Recommendation:** In the IMAP adapter, write qualifying attachments to a `tempfile.NamedTemporaryFile`
  and call `acquire_file(tmp.name)` on them, cleaning up the temp file afterward. Verify the
  temp file path is cleaned up even on ingest failure.

---

### MEDIUM

#### F8. Periodic task receives timestamp as first arg — workers need DB access for stream listing

- The `@app.periodic(cron=...)` decorated function receives an `int` timestamp as its first
  argument. The scheduler tick needs to query `streams` for enabled feeds due for polling.
  This is fine as long as the worker has DB access — it does, via `async_session`. No issue,
  noting for implementation clarity.

#### F9. Single-worker mode serializes polling — slow RSS fetch blocks next poll

- With a single worker at `concurrency=1`, a feed that takes 30 seconds to fetch blocks all
  subsequent poll jobs in the queue. The architecture doc acknowledges this ("serializes
  polling") as the known tradeoff of the simple first step. No action needed; just document
  it in the phase spec so future work knows to split workers.

#### F10. feedparser encodes strings as Unicode; some feeds produce malformed entries

- feedparser's `bozo` flag signals parsing errors. Entries from bozo feeds are partially
  parsed. The adapter should check `feed.bozo` and optionally log it (non-fatal; entries
  that parse are still usable).

#### F11. Email Link creation for threading requires Documents to be queryable by external_id

- `In-Reply-To` threading creates `reply-to` links between documents in the same email thread.
  The link requires looking up the parent document by its `external_id` (the Message-ID of the
  referenced message). This requires a DB query: `SELECT id FROM documents WHERE stream_id=$1
  AND external_id=$2`. Add a non-unique index on `(stream_id, external_id)` for this lookup —
  the unique constraint already exists but the query also benefits from an explicit supporting
  index on just `external_id` for cross-stream lookups (though in practice, threading is always
  within the same stream).

#### F12. `hermione mailbox add` must handle duplicate adds gracefully

- If `hermione mailbox add <host> <user>` is called twice with the same host/user, it should
  update the existing streams row (or print an error) rather than creating a duplicate entry.

---

### LOW

#### F13. Config additions need env-var naming

- Pydantic Settings reads from env vars. New settings like `stream_poll_interval_seconds`
  become `HERMIONE_STREAM_POLL_INTERVAL_SECONDS` by default (if a prefix is configured) or
  just `STREAM_POLL_INTERVAL_SECONDS`. Verify the env_file mapping is correct and document
  in the phase spec.

#### F14. The `streams` table `interval` column name conflicts with SQL reserved words on some engines

- `interval` is a PostgreSQL type name (though not a reserved keyword in standard SQL). Safe
  to use as a column name in Postgres but can trip up some query builders. Prefer
  `poll_interval_seconds` as the column name to be explicit.

---

## Coverage check

- **(a) Security surface:** F1-F3, F7 — credential handling, auth failure, temp file cleanup.
- **(b) Concurrency/race conditions:** F2 (duplicate ingest), F9 (serialized worker).
- **(c) Failure modes:** F3 (auth lockout), F4 (UIDVALIDITY reset), F7 (attachment memory/cleanup), F10 (bozo feed).
- **(d) Cost impact:** With local Ollama, cost is compute time. A feed producing 20 new items/day
  = 20 × (embed + summarize + entity extract) ≈ 3-5 min per cycle through local LLM. Multiple
  high-volume feeds will saturate the single ingest worker. Acceptable for a personal tool; not
  guessed — this follows from the existing pipeline benchmarks.
- **(e) Rollback safety:** All new tables/columns are additive. `stream_id`/`external_id` on
  `documents` are nullable — removing them is a safe `DROP COLUMN`. The `streams` table can be
  dropped independently. No existing ingest path changes.

## Open questions for the user

All open questions are `[INFORMATIONAL]` — resolved in the plan without user input needed:
- F1: wrapper approach, small crash window documented.
- F2: queueing_lock + IntegrityError handling, single-worker constraint noted.
- F5: RSS adapter owns its own HTTP fetch for the feed; `acquire_url` used for entry articles only.
- F6: `db_seed` updated to include rss/email.
- F7: temp file pattern for attachments.
- F11: threading index added alongside the unique constraint.
- F14: column named `poll_interval_seconds`, not `interval`.

No `[GATE-BLOCKING]` questions — proceeding directly to Stage 2.

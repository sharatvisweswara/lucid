# Personal Streams — Tester Review, Round 1

**Verdict: NEEDS_REVISION**

The design is well-structured and the spec audit catches the most obvious failure modes.
Several of the 12 scenarios are already addressed by the existing plan (F1–F7). The problems
below are gaps and ambiguities that the plan leaves unspecified, unhandled, or under-tested.

---

## Scenario-by-scenario findings

---

### EC-1 [MEDIUM] — Zero-entry feed on `feed add`

**Trigger:** `hermione feed add <url>` where the feed URL is valid but returns zero `<item>` elements.

**What happens:** feedparser returns `feed.entries = []`. The `poll_rss_stream` loop runs over
an empty list — no ingest jobs enqueued, cursor updated, stream created. This is correct
behaviour. The user gets no feedback that the feed is empty, however. The CLI shows the
stream as added with 0 documents and no error. If the user expected entries, they have
no indication whether the feed is empty by design or there is a configuration error.

**Impact:** Low correctness risk; moderate UX confusion. Not a data-loss issue.

**Fix:** In `feed add` and the first poll, log or print the number of entries processed.
If the count is zero on first add, print a warning: "Feed parsed but contains 0 entries."

**Test to write:** `test_feed_cli.py` — mock a valid RSS response with no `<item>` elements,
assert `feed add` succeeds (stream created), assert output contains a "0 entries" notice,
assert no documents are created.

---

### EC-2 [HIGH] — Duplicate `feed add` for same URL

**Trigger:** `hermione feed add https://example.com/rss` run twice.

**What happens:** The `streams` table has no unique constraint on `url`. The spec defines
only a unique partial index on `(stream_id, external_id)` for dedup on documents. Nothing
prevents inserting two rows with `kind=rss, url=<same>`. The second `feed add` creates a
second stream row. On the next scheduler tick, both streams are due; `scheduler_tick`
enqueues `poll_stream` for each. Even with `queueing_lock="poll:{stream_id}"`, the lock
is per-stream-id — two different stream IDs get two locks. Both polls succeed; both enqueue
`ingest_stream_item` jobs for all entries. The document dedup check is
`(stream_id, external_id)` — different stream IDs, same external_id — the unique partial
constraint does NOT fire. Every entry gets ingested twice.

**Impact:** Silent duplicate documents. No error, no warning, just two copies of every article
from that feed, forever. The `queueing_lock` mitigation documented in the plan does not help
here because it only prevents queueing the same stream-id twice — not two separate stream rows
for the same URL.

**Fix:**
1. Add a unique constraint on `streams.url` (or `streams(kind, url)` if you want to allow
   same URL for different kinds, which is unlikely for RSS).
2. In `create_stream`, catch the `IntegrityError` on URL uniqueness and surface a clear error.
3. In `hermione feed add`, query for an existing stream with the same URL before inserting;
   if found, print "Feed already subscribed (id=<id>)" and exit 0.

**Test to write:** `test_feed_cli.py` — call `feed add` twice for the same URL, assert second
call prints "already subscribed" and does NOT create a second streams row (assert COUNT=1).
Also `test_stream_models.py` — attempt DB-level duplicate URL insert, assert IntegrityError.

---

### EC-3 [HIGH] — RSS entry with no `id`, no `link`, no `title`

**Trigger:** A malformed feed entry where `entry.id`, `entry.link`, and `entry.title` are all
absent (or empty string after stripping).

**What happens:** The spec says dedup key is "entry.id or entry.link". If both are absent,
`external_id` is `None` (or an empty string, depending on implementation). This creates
two sub-problems:

(a) If `external_id = None`, the unique partial index `WHERE stream_id IS NOT NULL`
    does not cover this case — the partial index is on `(stream_id, external_id)` but
    PostgreSQL partial unique indexes on nullable columns will treat two NULLs as distinct
    (NULL != NULL), so every poll cycle re-ingests the same ghost entry.

(b) If `external_id = ""` (empty string), the unique constraint fires correctly — but the
    ingest content has no title, no link, and may have no body. `ingest_and_process` with
    an empty body will hit the `"normalization produced empty content"` guard and set
    `status = failed`. The document is created but useless.

(c) The `AcquiredContent.title` fallback is `url.rsplit("/", 1)[-1] or url` — but there
    is no URL to fall back to. The adapter must handle a missing title gracefully.

**Impact for (a):** Unbounded duplicate document creation on every poll for that entry.
**Impact for (b/c):** A failed document per phantom entry, logged as a processing error.

**Fix:**
- In `acquire_rss_entry`, require at least one of `entry.id` or `entry.link`. If both are
  missing, compute a content-hash of `entry.summary + entry.title` as the fallback
  `external_id`. If all three fields are absent, skip the entry and log a warning.
- Guard `AcquiredContent.title` with a non-empty fallback (e.g., `"Untitled entry <hash[:8]>"`).

**Test to write:** `test_rss_acquire.py` — pass a feedparser entry dict with no `id`,
no `link`, no `title`, no `summary`; assert the function either skips it (returns None)
or assigns a deterministic fallback external_id. Assert it does NOT return None external_id.

---

### EC-4 [HIGH] — `acquire_url` returns 404 for an RSS entry link

**Trigger:** RSS item has a valid `link` field, but by the time the ingest job runs the
article returns HTTP 404.

**What happens:** `acquire_url` calls `resp.raise_for_status()`. A 404 raises
`httpx.HTTPStatusError`. This propagates out of the ingest task. Procrastinate catches
unhandled exceptions in tasks and retries them (default retry behaviour). Without an
explicit retry configuration on `ingest_stream_item_task`, procrastinate will retry
indefinitely (or up to its default maximum). Each retry hits the dead URL again.

Additionally, the document was not yet created when the exception fires (the acquire step
is before `ingest_and_process`), so no document row is left orphaned — that part is fine.

But: the procrastinate job entry stays in the `procrastinate_jobs` table in a failed/retry
state. Without monitoring, the user never sees the failure. The stream's `consecutive_failures`
counter only increments if `record_stream_failure` is called — but that's in `poll_stream`,
not `ingest_stream_item_task`. A 404 on an individual entry does not propagate back to
the stream's failure counter.

**Impact:** Procrastinate retry queue bloat; silent per-item failure; no stream-level signal.

**Fix:**
- Catch `httpx.HTTPStatusError` with 4xx status in `ingest_stream_item_task` before calling
  `ingest_and_process`. On 404/410/451, log the dead link and return without error (no retry).
  On 429/5xx, allow retry (transient).
- Consider: a 410 Gone should arguably mark the entry as permanently dead (set a sentinel
  `external_id` to prevent re-polling), though this is uncommon.

**Test to write:** `test_stream_workers.py` — mock `acquire_url` to raise
`httpx.HTTPStatusError` with status 404; assert `ingest_stream_item_task` completes without
raising (no retry) and no document is created.

---

### EC-5 [CRITICAL] — IMAP UIDVALIDITY mismatch handling

**Trigger:** The stored cursor has `uidvalidity=1000, highest_uid=500`. The server
reports `UIDVALIDITY=1001` (mailbox was rebuilt/renamed).

**What happens (if UIDVALIDITY check is not implemented):** The poll issues
`UID SEARCH UID > 500` against the new numbering. UIDs 1–500 in the new namespace may be
entirely different messages from UIDs 1–500 in the old namespace. The query returns UIDs
above 500 in the new namespace; those messages are ingested. Messages with UIDs 1–500 in
the new namespace (which are different messages from what was previously ingested) are
silently skipped forever.

**What happens (with the F4 fix — cursor reset to highest_uid=0):** The reset is correct,
but the spec does not specify what happens to documents that were previously ingested under
the old UIDVALIDITY. Their `external_id` is `<uidvalidity>:<uid>` (e.g., `1000:42`). The
new namespace may assign UID 42 to a completely different message. The external_id for the
new message would be `1001:42` — different, so no collision. However, the old `1000:42`
documents remain in the corpus as orphaned content from the old numbering. No mention is
made of whether to delete or retain them.

**Secondary gap:** The spec says `external_id_for_message` falls back to `UIDVALIDITY:UID`
when Message-ID is absent. But the spec does not specify how UIDVALIDITY is obtained in
the acquire function — is it passed as a parameter? Read from cursor? This needs to be
explicit in the implementation spec.

**Impact:** Potential silent miss of messages with UIDs 1–(old highest_uid) in the new
namespace after a UIDVALIDITY change. Orphaned documents from old namespace stay in corpus.

**Fix:**
- The UIDVALIDITY check must fire in `poll_imap_mailbox` before any UID SEARCH, not in
  the acquire function.
- Pass UIDVALIDITY as an explicit parameter to `acquire_email_message` / `external_id_for_message`.
- Document the orphan retention decision explicitly (probably "keep old content, log notice
  of UIDVALIDITY change").

**Test to write:** `test_imap_acquire.py` — mock IMAP conn where stored uidvalidity=1000,
server reports 1001; assert cursor is reset to `{uidvalidity: 1001, highest_uid: 0}`;
assert the first search uses `UID SEARCH UID > 0`; assert no documents from old namespace
are re-ingested.

---

### EC-6 [HIGH] — Email with no text/plain and empty HTML body

**Trigger:** An email where the MIME tree contains `text/plain` with empty body and
`text/html` also with empty or whitespace-only body (e.g., a calendar invitation with
no text content).

**What happens:** The IMAP adapter follows the "text/plain → text/html fallback" preference.
Both are empty after stripping whitespace. The acquired content has `raw_bytes = b""` or
a tiny HTML skeleton. When this reaches `ingest_and_process`, `normalize()` runs on the
empty content. The existing guard `if not normalized.markdown.strip(): raise ValueError(...)` 
fires. The document is created with `status = failed`.

This is acceptable behaviour — but: the stream's `consecutive_failures` counter should NOT
increment for a single empty email (that's a per-item failure, not a stream failure). The
spec does not clearly distinguish between "stream-level transport failure" (which should
increment the failure counter) and "per-item content failure" (which should be logged but
not count against the stream's health).

**Impact:** If a mailbox contains many calendar invitations or empty emails, the failure
counter may accumulate and auto-disable a healthy stream.

**Fix:**
- Distinguish error categories in `ingest_stream_item`:
  - Transport/auth errors → `record_stream_failure`
  - Per-item content errors (empty body, parse failure) → log only, do not increment counter
- Add a `min_body_length` check in the IMAP adapter; if body is empty, skip the message
  with a DEBUG log rather than attempting ingest.

**Test to write:** `test_imap_acquire.py` — construct a MIME message with empty text/plain
and empty text/html; assert `acquire_email_message` either returns None (skip) or returns
an AcquiredContent with a flag indicating empty body; assert `poll_email_stream` does NOT
call `record_stream_failure` for this case.

---

### EC-7 [HIGH] — Email attachment > 100 MB

**Trigger:** An email with a 150 MB PDF attachment (base64-encoded in the MIME tree).

**What happens:** RFC822 bytes are fetched in full by `aioimaplib` before any size check.
A 150 MB attachment base64-encodes to ~200 MB of wire data. The IMAP FETCH downloads this
into memory. `extract_attachments` decodes the base64 into 150 MB bytes. A
`tempfile.NamedTemporaryFile` is written with those bytes. Then `acquire_file` reads the
file back into memory (via `p.read_bytes()` in the existing `acquire_file`). Peak memory
usage is ~3× the attachment size (raw FETCH response + decoded bytes + file read-back).

For a single-user personal tool this may be tolerable, but:
1. There is no size guard in the spec — a 2 GB PST attachment would OOM the process.
2. `acquire_file` reads the entire file into `raw_bytes` before passing to `ingest_and_process`.
   The existing ingest pipeline stores `raw_content` (the raw bytes) in the DB as a `LargeBinary`
   column. A 150 MB attachment would be stored in the `documents.raw_content` column — that is
   not a pgvector concern but it bloats the DB considerably.
3. The spec's R5 mitigation (temp file pattern) only addresses the MIME decode path, not the
   `acquire_file` read-back or the DB storage of raw bytes.

**Impact:** OOM on very large attachments; DB bloat from raw_content storage of large PDFs.

**Fix:**
- Add a `max_attachment_bytes` config setting (default e.g. 50 MB).
- In `extract_attachments`, skip attachments whose decoded size exceeds the limit; log a warning.
- Consider streaming the attachment decode directly to the temp file rather than holding bytes
  in memory.

**Test to write:** `test_imap_acquire.py` — construct a fake attachment payload whose
decoded size exceeds `max_attachment_bytes`; assert `extract_attachments` skips it and
logs a warning; assert no temp file is created for that attachment.

---

### EC-8 [HIGH] — Keyring unavailable (no backend)

**Trigger:** Running on a Linux headless server without libsecret/gnome-keyring installed,
or in a Docker container. `keyring.get_password(...)` raises `keyring.errors.NoKeyringError`
(or returns None silently on some backends).

**What happens:**
- `hermione mailbox add` prompts for password and calls `keyring.set_password(...)`.
  On a system with no keyring backend, this raises `NoKeyringError` or silently stores
  nowhere (some keyring implementations fall back to a plaintext file store). The stream
  row is created with `secret_ref` set, but the password is never actually persisted.
  On the next `mailbox poll`, `keyring.get_password(secret_ref)` returns None.
  The IMAP connect call receives `password=None`, which triggers an auth failure.
  The stream is then auto-disabled (F3 mitigation). The user has no way to re-authenticate
  because the same add/poll cycle repeats.

- On some platforms, `keyring` silently falls back to `keyrings.alt.file.PlaintextKeyring`,
  which stores credentials in a plaintext JSON file. This is a security downgrade the user
  may not be aware of.

**Impact:** Silent credential loss; stream immediately disabled after first poll; confusing
error message ("Authentication failed") when the real problem is the keyring.

**Fix:**
- In `hermione mailbox add`, after `keyring.set_password(...)`, immediately call
  `keyring.get_password(...)` to verify the round-trip. If the returned value does not
  match the stored password, abort with a clear error: "Keyring backend could not persist
  credentials. Install libsecret (Linux) or use macOS."
- Catch `keyring.errors.NoKeyringError` explicitly and print actionable instructions.
- Do not create the stream row if credential storage failed.

**Test to write:** `test_mailbox_cli.py` — mock `keyring.set_password` to raise
`NoKeyringError`; assert `mailbox add` exits with a non-zero code and prints an
actionable error; assert no stream row is created.
Also: mock `keyring.get_password` to return None after a successful set; assert same.

---

### EC-9 [MEDIUM] — `hermione feed poll` called while worker is already polling same feed

**Trigger:** Background worker is mid-execution of `poll_stream(stream_id=X)`. User
simultaneously runs `hermione feed poll X` from the CLI.

**What happens:** `hermione feed poll` calls `poll_rss_stream` (or equivalent) synchronously
in the CLI process. The worker task also runs it concurrently. The `queueing_lock` prevents
a second procrastinate job from being *enqueued* for the same stream — but the CLI call
bypasses procrastinate entirely, calling the service function directly.

Both the CLI poll and the worker poll fetch the feed and iterate entries. Both pass the
dedup check for entries not yet in documents. Both enqueue (or directly call) ingest for
the same items. The `IntegrityError` on `(stream_id, external_id)` fires on the second
ingest and is handled by `ON CONFLICT DO NOTHING` — but only after a document has been
created by the first and partially processed. The second ingest creates a second document
row, then the IntegrityError fires on the patch step, and the second document is NOT
stream-tagged. It exists as a duplicate document with `stream_id=NULL` (or tagged
via the ingest_stream_item wrapper, which then fails to patch).

Actually re-reading the plan more carefully: `ingest_stream_item` calls `ingest_and_process`
then patches. The ingest creates a document unconditionally. The patch uses ON CONFLICT
DO NOTHING on the `(stream_id, external_id)` unique constraint. So the second document
exists but is NOT tagged (stream_id remains NULL on it). It won't be deduplicated on future
polls because dedup queries `WHERE stream_id=X AND external_id=Y`. The second document
persists as an untagged duplicate.

**Impact:** Untagged duplicate documents when CLI poll races with worker poll.

**Fix:** The cleanest fix is to have `hermione feed poll` also use the queueing_lock
discipline — either enqueue via procrastinate (and wait) or acquire a DB advisory lock
keyed on stream_id before polling. Alternatively, add stream-id + external-id dedup
*before* calling ingest_and_process (a pre-check), not just after.

**Test to write:** `test_stream_service.py` — simulate two concurrent calls to
`ingest_stream_item` with the same (stream_id, external_id); assert only one document
exists after both complete; assert no untagged duplicate document exists.

---

### EC-10 [MEDIUM] — procrastinate scheduler_tick fires while DB is down

**Trigger:** Postgres is unavailable (restart, network partition) when the periodic
scheduler_tick task fires.

**What happens:** The `@app.periodic` task runs inside procrastinate's worker loop. When
the task tries to query `streams WHERE enabled AND due`, the DB connection fails with a
`psycopg.OperationalError`. Procrastinate marks the periodic task as failed and re-schedules
it for the next tick (next minute). This is procrastinate's built-in resilience — periodic
tasks are rescheduled, not dropped.

However, the spec does not mention this explicitly, and there is a subtlety: if the DB goes
down AFTER the scheduler enqueues `poll_stream` jobs but BEFORE those jobs execute, the
jobs sit in the procrastinate queue. When the DB comes back up, the jobs execute normally.
The `last_polled_at` cursor update in `poll_stream` prevents double-polling.

The one gap: if `update_stream_cursor` fails (DB down) mid-poll after items were already
enqueued for ingest, the cursor is not advanced. On the next poll, the same items are
re-fetched and re-deduped. The dedup prevents double ingestion — so this is safe but
results in wasted work.

**Impact:** Low correctness risk (dedup handles it). Medium operational annoyance (no monitoring).

**Fix:** No code change needed; document explicitly that cursor update failure is safe due to dedup.
Add a test asserting this.

**Test to write:** `test_stream_service.py` — simulate `update_stream_cursor` raising
`OperationalError`; assert that a subsequent poll with the un-advanced cursor does not
produce duplicate documents (dedup catches it).

---

### EC-11 [CRITICAL] — Crash window R1: document exists but stream_id/external_id not patched

**Trigger:** Worker crashes (OOM kill, SIGKILL, power loss) between `ingest_and_process`
returning and the `stream_id`/`external_id` patch committing.

**What happens (already identified as R1 in the risk audit):** The document exists in the
DB with `status=ready`, `stream_id=NULL`, `external_id=NULL`. On the next poll, the dedup
check queries `WHERE stream_id=X AND external_id=Y` — finds nothing — and enqueues a new
ingest job. The same article is ingested again, producing a second document.

The spec acknowledges this and calls the crash window "small" and re-ingestion "safe" (same
content, idempotent pipeline). This is correct for content integrity, but there are side
effects:
1. Each re-ingest creates additional chunks, summaries, and entity links — duplicating
   all derivative data.
2. If entity extraction ran on the first (untagged) document, it created `document_entities`
   rows. The second ingest creates another set. This does not cause errors but pollutes the
   entity graph.
3. There is no cleanup path for the untagged orphan document.

The spec says to document the window. It does not specify any recovery mechanism.

**Impact:** Orphaned documents and entity data after crash. Growing over time if the crash
is reproducible (e.g., OOM on large article) — same article crashes ingest repeatedly,
creating orphans each time.

**Fix beyond documentation:**
- In `ingest_stream_item`, before calling `ingest_and_process`, do a pre-check:
  `SELECT id FROM documents WHERE stream_id=X AND external_id=Y`. If found and status=ready,
  skip entirely. If found and status=processing (crash mid-pipeline), that's the existing
  orphan recovery problem — for now, skip and log.
- This pre-check is a read query, so it adds minimal overhead and closes the window on the
  dedup side. The crash window shrinks to "between pre-check and ingest_and_process", which
  is now a narrow in-memory window (no DB write at risk).

**Test to write:** `test_stream_service.py` — call `ingest_stream_item` with a mock that
raises mid-way through `ingest_and_process` (after document creation, before commit);
verify that on the second call with the same (stream_id, external_id), no second document
is created.

---

### EC-12 [MEDIUM] — Same Message-ID in two mailboxes (same IMAP account, different folders)

**Trigger:** A message is copied from INBOX to Archive. Both folders are monitored. The
message has Message-ID `<abc@example.com>`.

**What happens:** `external_id_for_message` returns the Message-ID. Both mailbox polls
encounter this Message-ID. The dedup check is `(stream_id, external_id)` — same stream_id
(same IMAP account stream), same external_id (same Message-ID). The unique partial constraint
fires on the second ingest — the `IntegrityError` is caught, and the duplicate is dropped.
So far so good.

But: in the scenario where the two mailboxes are tracked as *separate streams* (one stream
per folder, if that's the implementation model), `stream_id` differs. The dedup constraint
is `(stream_id, external_id)` — different stream_ids, same external_id — no collision.
Both copies are ingested.

The spec says `config.mailboxes` is a list under a single stream row (one stream per IMAP
account). If mailboxes within a single account are polled as a single stream with per-mailbox
cursors, then the stream_id is the same and dedup works. But the spec is ambiguous about
whether `highest_uid` is tracked per-mailbox or globally. The UIDVALIDITY reset spec says
`cursor[mailbox] = {uidvalidity: ..., highest_uid: 0}` — implying per-mailbox cursor
entries. Good. But the external_id for a message fetched from INBOX vs Archive would need
to use the Message-ID (not the UIDVALIDITY:UID fallback) to deduplicate correctly — because
the same message has different UIDs in different folders.

**Gap:** If Message-ID is present, dedup works. If Message-ID is absent (uncommon but
valid per RFC 2822), the fallback is `UIDVALIDITY:UID`. Two copies of the same message in
two folders have different UIDs → different external_ids → duplicate ingestion.

**Impact:** Duplicate documents for messages without Message-ID that appear in multiple folders.

**Fix:**
- Prioritize Message-ID in `external_id_for_message`. This is already the spec.
- Additionally, compute a content-hash (SHA-1 of the raw RFC822 body) as a secondary
  dedup key for messages lacking Message-ID.
- Document the multiple-folder dedup assumption explicitly.

**Test to write:** `test_imap_acquire.py` — construct two MIME messages identical in body
but fetched from different folders (different UIDs), one with Message-ID and one without;
assert that the one with Message-ID produces the same external_id regardless of folder;
assert that the one without Message-ID produces different external_ids (fallback to UID),
and document this as a known limitation.

---

## Additional gap not in the 12 scenarios

### EC-13 [HIGH] — `ingest_and_process` does not accept `stream_id`/`external_id` and the cursor/patch split is fragile

This is a structural observation about the two-transaction design. The spec correctly
identifies the crash window (R1/F1) but the proposed mitigation (`ingest_stream_item`
wrapper + second-transaction patch) has a second flaw not acknowledged:

`ingest_and_process` returns `(doc_id, final_status)`. If `final_status = DocumentStatus.failed`,
the document exists but failed processing. `ingest_stream_item` still patches `stream_id`/`external_id`
on it. This is actually correct behaviour — the dedup should prevent re-ingestion of
content that will fail for the same structural reason every time. But the spec does not
state this explicitly. If the implementation skips the patch on failed documents, every
poll cycle will re-attempt ingesting the same failing article.

**Fix:** Spec should state explicitly: "patch stream_id/external_id even if status=failed,
to prevent infinite re-ingest of poisoned content."

**Test to write:** `test_stream_service.py` — ingest_stream_item where ingest_and_process
returns status=failed; assert stream_id and external_id are still patched on the failed document.

---

## Summary of severity distribution

| Severity | Count | IDs |
|---|---|---|
| CRITICAL | 2 | EC-5, EC-11 |
| HIGH | 6 | EC-2, EC-3, EC-4, EC-6, EC-7, EC-8, EC-13 |
| MEDIUM | 3 | EC-1, EC-9, EC-10, EC-12 |

(EC-13 counted in HIGH; the count is 7 HIGH total.)

---

## Missing tests (consolidated)

1. `test_stream_models.py` — unique constraint on `streams.url` fires on duplicate URL insert.
2. `test_rss_acquire.py` — zero-entry feed: stream created, 0 documents, no error.
3. `test_rss_acquire.py` — entry with no id/link/title/summary: skipped or deterministic fallback external_id; never None.
4. `test_rss_acquire.py` — entry with no id but valid link: external_id = link URL.
5. `test_feed_cli.py` — `feed add` twice same URL: second call prints "already subscribed", stream count = 1.
6. `test_stream_workers.py` — `ingest_stream_item_task` with 404 from acquire_url: task completes without raising, no document created.
7. `test_stream_workers.py` — `ingest_stream_item_task` with 5xx from acquire_url: task raises (allows retry).
8. `test_imap_acquire.py` — UIDVALIDITY mismatch: cursor reset to `{uidvalidity: new, highest_uid: 0}`, next search uses UID > 0.
9. `test_imap_acquire.py` — email with empty text/plain and empty text/html: skipped, no stream failure counter increment.
10. `test_imap_acquire.py` — attachment exceeding max_attachment_bytes: skipped with warning, no temp file created.
11. `test_mailbox_cli.py` — keyring.NoKeyringError on set_password: exit non-zero, no stream row created.
12. `test_mailbox_cli.py` — keyring round-trip returns None: exit non-zero, no stream row created.
13. `test_stream_service.py` — two concurrent `ingest_stream_item` calls same (stream_id, external_id): one document, no untagged duplicate.
14. `test_stream_service.py` — `ingest_stream_item` where ingest_and_process returns failed: stream_id and external_id still patched.
15. `test_stream_service.py` — cursor update failure (DB error): subsequent poll with un-advanced cursor does not produce duplicate documents.
16. `test_imap_acquire.py` — same message (with Message-ID) in two folders: same external_id; second ingest is deduplicated.
17. `test_imap_acquire.py` — same message (without Message-ID) in two folders: different external_ids (known limitation, documented).

---

## What the design handles correctly

- **F1 (crash window R1):** Acknowledged, wrapper approach is correct.
- **F2 (concurrent poll dedup):** `queueing_lock` + IntegrityError handling covers the procrastinate-to-procrastinate concurrency case.
- **F3 (IMAP auth lockout):** Immediate disable on auth failure, not counted as transient failure.
- **F4 (UIDVALIDITY reset):** Reset to `{uidvalidity: new, highest_uid: 0}` is the correct fix.
- **F5 (ETag/conditional GET):** RSS adapter owns its own HTTP fetch; correct separation.
- **F7 (large attachment temp file):** Temp file pattern described.
- **F10 (bozo feed):** Non-fatal, log and continue.
- **Unique partial index on (stream_id, external_id):** Correct — won't collide with manually ingested NULL docs.
- **`queueing_lock` on poll tasks:** Prevents procrastinate-level double enqueue.
- **Backfill bound on first add:** Prevents overwhelming the ingest queue on initial subscription.

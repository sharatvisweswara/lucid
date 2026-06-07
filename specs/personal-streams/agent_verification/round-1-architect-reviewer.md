# Architect Review — Personal Streams — Round 1

## VERDICT: NEEDS REVISION

## Summary

The design follows industry patterns correctly (UID cursors, conditional GET, keyring for credentials, partial unique index for dedup). Two CRITICAL implementation bugs must be fixed before any code is written: the queueing_lock decorator misuse and the ingest_and_process return-type mismatch. Three HIGH findings address data loss scenarios under crash/restart and failure conditions that the risk table either understates or does not cover.

---

## Instruction Compliance

The plan covers everything asked. All eight phases map to concrete files and tests. The "do not change ingest_and_process signature" constraint is respected. However, the wrapper design that works around that constraint (ingest_stream_item) has correctness gaps addressed below.

---

## Critical Issues (must fix before proceeding)

### A1 — `queueing_lock=f"poll:{stream_id}"` in `@app.task` decorator is impossible

**Location:** `specs/personal-streams/README.md` Phase 3 spec; `workers/streams.py` (planned)

**Why it's wrong:** The `queueing_lock` argument to `@app.task` is a static string stored as `self.queueing_lock` at decoration time (confirmed in `procrastinate/tasks.py` line 119). At module load, `stream_id` does not exist. If written as a literal string `"poll:{stream_id}"`, every single feed shares the same queueing lock — only one poll job can be queued at a time across all feeds globally. If written as an actual f-string, it's a `NameError`.

**Fix:** Remove `queueing_lock` from the decorator. In `scheduler_tick`, defer each poll job as:

```python
await poll_stream_task.configure(
    queueing_lock=f"poll:{stream_id}"
).defer_async(stream_id=str(stream_id))
```

`Task.configure()` accepts `queueing_lock` as a per-call override (tasks.py lines 225, 238-239). Add a test asserting that the deferred job has the correct per-stream lock value.

---

### A2 — `ingest_and_process` return annotation says `uuid.UUID` but actual return is a 2-tuple

**Location:** `src/hermione/ingest/service.py` lines 33 and 136

**Why it's wrong:** The function is annotated `-> uuid.UUID` but line 136 is `return doc_id, final_status`. All callers that are correct (e.g. `ingest_url` at line 155) already unpack both values: `doc_id, status = await ingest_and_process(...)`. The planned `ingest_stream_item` wrapper spec says "calls ingest_and_process then patches stream columns" without specifying the unpack. An implementer trusting the type annotation will write `doc_id = await ingest_and_process(...)`, receive a tuple, and then pass a tuple to the subsequent UPDATE — silently storing the wrong value or crashing at runtime.

**Fix:** Fix the annotation on `ingest_and_process` to `-> tuple[uuid.UUID, DocumentStatus]`. In the Phase 1 spec for `ingest_stream_item`, explicitly show the unpack: `doc_id, status = await ingest_and_process(acquired, source_name)`.

---

## High Issues (should fix before shipping)

### A3 — Cursor advances before ingest jobs complete; crash between poll and ingest causes permanent data loss

**Location:** Architecture diagram, Phase 3

**Why it matters:** `poll_stream` updates `cursor + last_polled_at` after enqueuing ingest jobs, not after they complete. If the worker restarts between cursor commit and ingest task execution:

1. The conditional-GET cursor (ETag/Last-Modified) or IMAP UID now points past those entries.
2. The entries have no committed document row with `stream_id/external_id`.
3. On next poll, the feed server returns 304 or the IMAP search returns no new UIDs — the entries are silently dropped forever.

The plan's R1 risk note only covers the crash window *inside* `ingest_stream_item` (doc created, not tagged). It does not cover this larger window where the cursor is authoritative.

**Fix:** Two paths:

**Option A (simpler, correct for single-worker):** Advance the cursor only after ingest completes. For RSS this means `poll_stream` awaits `ingest_stream_item` directly (or blocks on deferred task completion — but procrastinate doesn't support that easily). More practical: make `poll_rss_stream` call `ingest_stream_item` synchronously rather than enqueuing a separate job for RSS. Only email (large byte payloads) needs the separate queue.

**Option B (keep async queuing):** Treat the cursor as a performance hint only, not a dedup authority. On each poll, re-check every entry returned by the feed against the `documents` unique constraint regardless of cursor position. Advance the cursor to reduce round-trips, but never rely on it to skip entries that lack a document row. This is closer to how Miniflux works.

---

### A4 — Temp file for IMAP attachments has no guaranteed cleanup on ingest failure

**Location:** `specs/personal-streams/README.md` Phase 6; `spec_audit.md` F7

**Why it matters:** The plan says "write to `tempfile.NamedTemporaryFile`, clean up afterward" without specifying the failure path. If `acquire_file` or `ingest_and_process` raises, and the temp file was opened with `delete=False` (required because `acquire_file` takes a path and the file must persist past the `with` block), an exception before the manual `os.unlink` leaks the file. For large email attachments (100 MB PDFs) this is a real disk leak that accumulates silently.

**Fix:** Require this exact pattern in Phase 6's implementation spec:

```python
import os, tempfile
tmp_path = None
try:
    with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tmp:
        tmp.write(raw_attachment_bytes)
        tmp_path = tmp.name
    acquired = acquire_file(tmp_path)
    await ingest_stream_item(acquired, ...)
finally:
    if tmp_path and os.path.exists(tmp_path):
        os.unlink(tmp_path)
```

Add a test that mocks `ingest_and_process` to raise and then asserts the temp file was deleted.

---

### A5 — RSS re-fetch failure in ingest job leaves entry with no document row, causing infinite re-enqueue

**Location:** `specs/personal-streams/README.md` Phase 3 Note on serialization, Risk R7

**Why it matters:** The plan's decision is: pass entry link to ingest job, re-fetch in the worker. If the re-fetch fails (paywall, 404, rate-limit), `ingest_and_process` either fails or never runs. The entry has no committed document row with `stream_id/external_id`. On next poll, the dedup check finds nothing for this `external_id` and re-enqueues the ingest job. This repeats on every poll until the feed rotates the entry. R7 is marked LOW but the consequence is unbounded task churn.

**Fix:**

1. In `ingest_stream_item`, if `acquire_url` fails, attempt fallback to `entry.summary` or `entry.content` from the feedparser entry (pass this metadata into the job args alongside the URL).
2. Whether or not ingest succeeds, write a document row with `stream_id`/`external_id` set. On `acquire_url` failure, set `status=failed`. This makes the dedup check work correctly and stops re-queuing.
3. Update R7 severity to MEDIUM.

---

## Medium Issues (should fix)

### A6 — `procrastinate_jobs` table accumulates unboundedly without delete policy

**Location:** `specs/personal-streams/README.md` Decisions Made, Phase 3

Every minute, procrastinate defers a `scheduler_tick` job. Each completed job row stays in `procrastinate_jobs` unless a delete policy is configured. Over a year: ~525,600 rows from scheduler_tick alone, plus poll and ingest rows. For a local Postgres instance this is not catastrophic but it will slow table scans over time.

**Fix:** Add `worker_defaults={'delete_jobs': 'always'}` to the `App` constructor in `workers/__init__.py`, or register procrastinate's built-in `remove_old_jobs` periodic task. Document this in Phase 3.

---

### A7 — IntegrityError + delete-duplicate recovery in `ingest_stream_item` is over-complex and probably wrong

**Location:** `specs/personal-streams/README.md` Phase 1; `spec_audit.md` F2

The F2 mitigation says: catch `IntegrityError` on the patch UPDATE, delete the duplicate document. But `ingest_and_process` commits its own session before the patch. The "duplicate" document (created by the second concurrent job) has no `stream_id`/`external_id` — the patch would try to set them and find the unique constraint already satisfied by the first job. The second document just silently exists with NULL stream provenance. Identifying and deleting it from inside the wrapper without a race is non-trivial.

**Fix:** Simplify. The primary guard is queueing_lock (correctly implemented per A1). Add a pre-flight SELECT before calling `ingest_and_process`:

```python
existing = await session.execute(
    select(Document.id).where(
        Document.stream_id == stream_id,
        Document.external_id == external_id
    )
)
if existing.scalar_one_or_none():
    return existing_doc_id, DocumentStatus.ready
```

Keep the IntegrityError handler as last-resort, but it should return the existing doc_id rather than delete anything.

---

### A8 — In-Reply-To link creation silently fails when parent email arrives out of order

**Location:** `specs/personal-streams/README.md` Phase 6

If a reply arrives before the original (common with bulk IMAP backfill), the parent `external_id` lookup returns nothing. The plan does not specify the behavior.

**Fix:** Log at DEBUG and skip. Document explicitly in Phase 6. A future enrichment pass can backfill threading links — add a note to `docs/future/` for this.

---

### A9 — Phase rollback instructions imply independent rollback but phases are tightly coupled

**Location:** `specs/personal-streams/README.md` Phase 1-7 rollback sections

Each phase says "delete new files; revert changes". But Phase 1's service.py imports the Stream model from Phase 0's migration. Phase 2's CLI imports Phase 1's service. Rolling back Phase 1 without Phase 0 leaves dead schema. Rolling back Phase 0 without Phase 1-7 breaks every import.

**Fix:** Add to each phase rollback: "Phases must be rolled back in reverse order (7 → 0). Phase N rollback requires all phases > N to be rolled back first." Add a single "full rollback" section at the end of the README: reverse-order file deletions followed by `alembic downgrade base`.

---

## Low Issues (nice to fix)

### A10 — Partial unique index must use `Index(..., postgresql_where=...)`, not `UniqueConstraint`

**Location:** `specs/personal-streams/README.md` Phase 0 DB additions

SQLAlchemy's `UniqueConstraint` does not support a WHERE clause. Using it will silently create a full (non-partial) unique constraint, conflicting on `(NULL, NULL)` pairs from manually ingested documents — or more likely, the NULL/NULL case will just not be captured and produce unexpected behavior. The partial constraint requires:

```python
Index(
    'uq_documents_stream_external',
    'stream_id', 'external_id',
    unique=True,
    postgresql_where=text('stream_id IS NOT NULL')
)
```

Add to Phase 0 tests: verify NULL/NULL inserts don't conflict; verify duplicate (stream_id, external_id) does raise IntegrityError.

---

### A11 — `ON DELETE` behavior for `documents.stream_id` FK is unspecified

**Location:** `specs/personal-streams/README.md` Phase 2 (`hermione feed remove`)

If a stream row is deleted and the FK has no ON DELETE clause, Postgres will reject the delete if any documents reference that stream_id. The CLI command will fail unless the migration specifies `ON DELETE SET NULL`.

**Fix:** Add `ON DELETE SET NULL` to the `documents.stream_id` FK in the migration. Document in `hermione feed remove` help text: "Documents from this feed are retained but unlinked."

---

### A12 — Config env var names for new stream settings are undocumented

**Location:** `specs/personal-streams/README.md` Phase 0; `src/hermione/config.py`

`config.py` uses `pydantic_settings.BaseSettings` without an env prefix. New fields (`stream_poll_interval_seconds`, `stream_backfill_count`, `stream_failure_threshold`) map to env vars by their exact name, uppercased. This is not documented anywhere in the plan.

**Fix:** Add a comment block to Phase 0 listing the expected env var names: `STREAM_POLL_INTERVAL_SECONDS`, `STREAM_BACKFILL_COUNT`, `STREAM_FAILURE_THRESHOLD`. If `.env.example` exists, update it.

---

## What's Good

- The decision to own a separate HTTP fetch for feed XML (not re-using `acquire_url`) is correct: conditional GET requires reading response headers that `acquire_url` currently discards.
- Storing only `secret_ref` in the DB (never the credential) is the right call. The keyring integration is scoped correctly to CLI-only.
- The partial unique index design (`WHERE stream_id IS NOT NULL`) is correct and avoids spurious conflicts on the large existing population of manually ingested documents.
- Separating `poll` and `ingest` queues is the right architecture even at single-worker concurrency — it makes future queue splitting a config change rather than a code change.
- TDD plan is complete with realistic integration points (real test DB for persistence, mocked I/O for HTTP/IMAP/AI).
- The UIDVALIDITY reset specification (cursor reset to `highest_uid=0`) is precise and correct.
- The failure backoff + auto-disable design for IMAP auth errors is the correct pattern to prevent account lockout.

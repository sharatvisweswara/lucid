## VERDICT: NEEDS REVISION

## Summary

All CRITICAL and HIGH findings from round 1 are fixed. Two new issues require attention: the
architecture diagram contradicts the A3 design fix (RSS synchronous in poll_stream), and the
email ingest path passes a `tmp_path` across procrastinate task boundaries — a cross-task temp
file handoff that is fragile even in a single-worker deployment.

---

## Round-1 Finding Disposition

### A1 (CRITICAL) — queueing_lock per-call via .configure()
**FIXED.** Phase 3 Step 1 shows exactly `await poll_stream.configure(queueing_lock=f"poll:{stream_id}").defer_async(stream_id=str(stream_id))` with an explicit callout that the decorator cannot reference stream_id. Decisions section also confirms this. Evidence: README.md lines 265–270.

### A2 (CRITICAL) — ingest_and_process return-type annotation
**FIXED.** Phase 0 Step 4 says "Fix `ingest_and_process` annotation to `-> tuple[uuid.UUID, DocumentStatus]`". Phase 1 `ingest_stream_item` spec explicitly shows `doc_id, status = await ingest_and_process(...)` unpacking. Evidence: README.md lines 134, 177.

### A3 (HIGH) — ETag advanced before ingest jobs complete
**FIXED.** Design changed: RSS ingest is now synchronous inside `poll_rss_stream` (no separate enqueue). ETag advances only after all entries are processed and tagged. `hermione feed reset-cursor` added for manual recovery. Evidence: README.md lines 183–186, Phase 3 worker dispatch comment, Decisions section line 464.

### A4 (HIGH) — Temp file for IMAP attachments not cleaned on exception
**FIXED.** Phase 6 Step 3 explicitly requires `with tempfile.NamedTemporaryFile(delete=False) as tmp: try: ... finally: os.unlink(tmp.name)` and states "required; tested." Evidence: README.md line 361.

### A5 (HIGH) — RSS 404 causes infinite re-enqueue
**FIXED.** Resolved by A3 (synchronous RSS ingest) + EC-11 (unconditional patch). Phase 1 `poll_rss_stream` documents the fallback chain and writes a failed document with stream tags set if no content. Evidence: README.md lines 185–187.

### A6 (MEDIUM) — procrastinate job table grows unboundedly
**FIXED.** Phase 0 Step 6 adds `worker_defaults={"delete_jobs": "always"}` to the App definition. Evidence: README.md line 136.

### A7 (MEDIUM) — IntegrityError + delete-duplicate logic
**FIXED.** `ingest_stream_item` now has a pre-flight SELECT; returns existing doc_id immediately if already present. IntegrityError handler kept as last resort and no longer deletes. Evidence: README.md lines 176–180.

### A8 (MEDIUM) — Email In-Reply-To parent not yet ingested
**FIXED.** Phase 6 Step 4 says "If parent document not yet ingested (out-of-order arrival), log DEBUG and skip — non-fatal." Evidence: README.md line 363.

### A9 (MEDIUM) — Phase rollback ordering not stated per-phase
**PARTIALLY FIXED.** Phase 0 rollback now says "Full rollback requires rolling back later phases first." But Phase 1 rollback says only "delete the new files; revert pyproject.toml" — no coupling note. Phase 2, 3, 5, 6, 7 rollback sections are also silent on reverse-order dependency. The fix was requested on each phase's rollback block. Evidence: README.md lines 152–153 (Phase 0 has it), line 227 (Phase 1 does not).

### A10 (LOW) — Partial unique index needs Index not UniqueConstraint
**FIXED.** Phase 0 Step 2 explicitly uses `Index('uq_documents_stream_external', ..., postgresql_where=text('stream_id IS NOT NULL'))` and calls out NOT using UniqueConstraint. Evidence: README.md lines 132.

### A11 (LOW) — ON DELETE SET NULL not specified
**FIXED.** Phase 0 Step 2 specifies `ON DELETE SET NULL`. Phase 2 documents the behavior in CLI help text. Evidence: README.md lines 131, 240.

### A12 (LOW) — env var names not documented
**NOT FIXED.** Phase 0 Step 3 lists Python field names but does not state the expected env var names (STREAM_POLL_INTERVAL_SECONDS, etc.) and does not mention `.env.example`. Low severity, does not block implementation.

---

## Critical Issues (must fix before proceeding)

### N1 — Email ingest passes tmp_path across procrastinate task boundaries: fragile on worker restart

**Location:** Phase 3 Step 1 (`ingest_email_message` task signature), Phase 6 Step 3 (email flow)

**Detail:** `poll_imap_mailbox` writes RFC822 bytes to a temp file, advances the UID cursor
per-message, then enqueues `ingest_email_message(stream_id, uid, uidvalidity, tmp_path, ...)`.
The email ingest task reads from `tmp_path` and cleans up in `try/finally`.

The UID cursor advances before the ingest task runs. If the worker process dies after the
UID cursor is committed and the ingest job is enqueued but before the ingest task picks it up,
the temp file is gone (OS restart, `/tmp` purge, disk eviction on Linux). The ingest task
then fails to open `tmp_path`, the document is never written, and the UID is already advanced
so the message is permanently skipped.

For a single-worker personal tool that never restarts, this is unlikely to fire. But the plan
advertises "IMAP: UID incremental fetch" as crash-safe via per-message cursor advance — a claim
that is only true for the transient case, not for cross-reboot or `/tmp` eviction scenarios.

`reset-cursor` (added in Phase 2) is listed for RSS recovery. It should also be added
explicitly for the email case, with a note that the message will be re-fetched.

**Fix:** Two options:
(a) Keep the `tmp_path` approach but document explicitly that temp files are written to a
persistent directory (`settings.data_dir / "imap_tmp"`, not `/tmp`) and the ingest task
falls back to re-fetching the raw message via IMAP UID fetch if the path is missing.
(b) Store RFC822 bytes in procrastinate's job args (JSON-encoded base64) with a size cap
(e.g., 1 MB). Beyond the cap, use option (a). For a personal tool with normal email traffic
this covers the vast majority of messages without temp files.

At minimum, add a risk entry for this scenario and confirm `hermione mailbox reset-cursor`
is callable as a recovery path when the ingest task fails permanently due to missing tmp_path.

---

## Warnings (should fix)

### W1 — Architecture diagram still shows ingest queue for all items; contradicts A3 fix

**Location:** README.md lines 60–67 (architecture ASCII diagram)

The diagram shows `poll_stream` enqueuing all items to `queue="ingest"` via
`ingest_stream_item_task`. But the A3 fix made RSS ingest synchronous inside the poll job.
The diagram is now inaccurate for RSS and only correct for email. A reader following the
diagram will implement the wrong design for RSS.

**Fix:** Update the diagram to show two paths:
- RSS: `poll_rss_stream` calls `ingest_stream_item` directly (no ingest queue)
- Email: `poll_imap_mailbox` → enqueue `ingest_email_message` (ingest queue)

### W2 — A9 partially applied: Phase 1–7 rollback blocks still missing reverse-order note

**Location:** Phase 1 rollback (line 227), Phase 2 rollback (line 251), Phase 3 rollback (line 288), Phase 5 rollback (line 335), Phase 6 rollback (line 385), Phase 7 rollback (line 414)

Only Phase 0 has the "Full rollback requires rolling back later phases first" note. If
someone rolls back Phase 1 without touching Phase 0, the `Stream` model and migration exist
but the service layer is gone — imports will fail. The reverse-order constraint belongs on
each phase.

**Fix:** Add one sentence to each rollback block: "Phases after this one must be rolled back first."

---

## Suggestions (nice to have)

- A12 is still not fixed (env var names). Low effort: add a comment block to config.py listing
  STREAM_POLL_INTERVAL_SECONDS, STREAM_BACKFILL_COUNT, etc. with defaults.
- The `hermione mailbox reset-cursor` command is implied by Phase 7 but not explicitly listed.
  Add it to Phase 7 Step 3 alongside `reset-cursor` for symmetry with Phase 2.
- Phase 3 test list (`test_stream_workers.py`) does not include a test for the `queueing_lock`
  value being set correctly on the deferred job. The round-1 fix for A1 suggested adding this
  test but it does not appear in Phase 3 tests.

---

## What's Good

- Every CRITICAL and most HIGH findings from round 1 are addressed cleanly and specifically.
- The A3 design change (synchronous RSS ingest) is the right call for a personal tool and is
  correctly threaded through Phase 1, Phase 3, the decisions log, and the risk table.
- The unconditional stream tag patch (EC-11 + A5) is now explicit in the spec and has a named
  test case, which is exactly the right way to guard that invariant.
- The queueing_lock fix in Phase 3 is textbook-correct and the explanatory comment prevents
  regressing it.
- `record_stream_failure` scope (transport-only, not per-item) is now clearly distinguished
  in Phase 1, Phase 6, and the decisions list — this is a subtle but important correctness
  boundary.
- Keyring round-trip verify in Phase 7 is a practical, user-facing fix that actually helps.

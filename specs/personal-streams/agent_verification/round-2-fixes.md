# Round 2 Fixes

## N1 (architect CRITICAL) — tmp_path across procrastinate task boundary

**Finding:** `ingest_email_message` task receives a filesystem path stored in a Postgres job row.
Worker restart or `/tmp` eviction between cursor advance and task execution permanently loses the
message. Also flagged by TM-8: any path string in job args is a security risk.

**Fix:** Eliminate tmp_path from job args entirely. `ingest_email_message` task receives only
`(stream_id, mailbox, uid, uidvalidity)`. The task re-establishes an IMAP connection (using
the stream's config + keyring credential) and re-fetches the specific UID via
`UID FETCH <uid> RFC822`. This is one extra IMAP round-trip per message but removes both
the file-persistence fragility and the path-injection risk.

Updated Phase 6: `poll_imap_mailbox` no longer writes temp files during polling.
Temp files are used only inside the `ingest_email_message` task itself (for attachment
handling), created and cleaned up within the same task execution.

Updated Phase 3: `ingest_email_message` signature becomes
`ingest_email_message(stream_id: str, mailbox: str, uid: int, uidvalidity: int)`.

## NEW-2 (tester MEDIUM) — auth failure path ambiguity in record_stream_failure

**Finding:** Phase 6 says `record_stream_failure` is called on "transport/auth failures"
but also says auth failures must NOT increment `consecutive_failures`. This is contradictory.

**Fix:** Phase 6 clarified: auth failures call `disable_stream_immediately(stream_id, reason)`
— a separate function that sets `enabled=False` and `last_error` to a fixed string, without
touching `consecutive_failures`. `record_stream_failure` is for non-auth transport errors only
(network timeout, IMAP connect failure, etc.). Decisions section updated accordingly.

## W1 (architect) — architecture diagram contradiction

**Finding:** Diagram still shows all items going to `queue="ingest"` via `ingest_stream_item_task`.
A3 fix made RSS ingest synchronous in the poll job.

**Fix:** Diagram updated to show two paths from `poll_stream`:
- RSS: `ingest_stream_item` called inline (no queue hop)
- Email: `ingest_email_message` enqueued to `queue="ingest"`

## W2 (architect) — phase rollback coupling not noted in phases 1-7

**Fix:** Added one-sentence rollback dependency note to Phase 1–7 rollback blocks.

## TM-8 (threat-modeler MEDIUM) — resolved by N1 fix

tmp_path eliminated from job args. No arbitrary path serialized into Postgres.

## TM-9 (threat-modeler MEDIUM) — DNS rebinding bypasses SSRF guard

**Finding:** SSRF guard resolves hostname at `add_feed` call time; actual fetch fires minutes
later after potential DNS rebinding.

**Fix:** Phase 1 `fetch_feed` spec: immediately before opening the HTTP connection, resolve
the feed URL's hostname and validate the resolved IP against the RFC1918/loopback/link-local
blocklist. Same validation added to the `add_feed` MCP tool and CLI. The guard runs at both
subscription time and at each fetch.

## Low / documentation fixes

- **A9/W2:** Phase 1–7 rollback blocks each get "Phases after this one must be rolled back first."
- **A12:** Config additions include env-var name documentation in Phase 0.
- **TM-NEW1:** Risk table entry added for UIDVALIDITY orphan documents (known gap, no action needed).
- **NEW-3:** Noted as known limitation in risk table: temp file orphan on ingest worker crash.
- **EC-12:** Noted in risk table: same message in multiple mailboxes with no Message-ID → separate documents per folder (acceptable; content-hash dedup is a future improvement).
- **EC-9:** Risk table entry: CLI poll + worker poll race is MEDIUM, guarded by pre-flight SELECT + IntegrityError; the concurrent-dedup path leaves no permanent duplicates.

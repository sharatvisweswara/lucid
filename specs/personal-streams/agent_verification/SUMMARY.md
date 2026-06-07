# Agent Verification — Stage 3 Consolidated

| Reviewer | R1 verdict | R2 verdict | R3 verdict | Final |
|---|---|---|---|---|
| architect-reviewer | needs_revision (2C/5H) | needs_revision (1C/2W) | approve | APPROVE |
| tester | needs_revision (2C/7H) | approve (1M new) | n/a | APPROVE |
| threat-modeler | needs_revision (1H/3M) | needs_revision (2M new) | approve | APPROVE |

## What was actually broken (by category)

### Category 1: Procrastinate API misuse
`queueing_lock` cannot be a decorator argument referencing per-call data. Fixed to use
`.configure(queueing_lock=...).defer_async(...)` in the scheduler tick. This would have caused a
global single-feed-at-a-time lock or a NameError at load.

### Category 2: Crash-safety and ETag advance
RSS `poll_stream` advanced ETag before ingest jobs completed. A worker crash in that window
permanently loses items (next poll gets 304). Fixed by making RSS ingest synchronous inside
the poll job — ETag only advances after all entries are tagged.

### Category 3: Dedup invariant — unconditional stream tag patch
`ingest_stream_item` must patch `stream_id`/`external_id` even when `status=failed`. Without
this, failed items are re-enqueued on every subsequent poll (infinite loop). Made explicit in
spec with a named test case.

### Category 4: IMAP correctness
Two bugs: (a) UIDVALIDITY not threaded to `external_id_for_message` — fallback ID impossible
to construct. (b) UIDVALIDITY cursor reset must zero out `highest_uid`; not specifying this
would silently miss messages. Both fixed explicitly in Phase 6 spec and tests.

### Category 5: tmp_path across task boundaries
`ingest_email_message` task originally serialized a filesystem path into Postgres. Worker restart
or `/tmp` eviction permanently loses the message (UID cursor already advanced). Fixed by
redesigning the task to accept only (stream_id, mailbox, uid, uidvalidity) and re-fetch via
IMAP at execution time. Also resolved TM-8 (path injection risk).

### Category 6: Auth failure vs transport failure distinction
Two issues conflated: (a) `record_stream_failure` must NOT be called on auth failures (wrong:
increments `consecutive_failures`). (b) The plan said "`record_stream_failure` on transport/auth
failures" — contradicts (a). Resolved with a separate `disable_stream_immediately()` path for
auth failures only.

### Category 7: Security surfaces
TM-1: Email → LLM prompt injection — context marker added in Phase 6.
TM-2/TM-9: SSRF at MCP/CLI subscription + DNS rebinding at fetch time — guard runs at
both subscription time and at each `fetch_feed` call.
TM-3: `last_error` sanitization for IMAP auth failures.
TM-4: `secret_ref` using opaque UUID path.

### Category 8: Data integrity
EC-2: No UNIQUE(kind, url) on streams — duplicate subscriptions would create two dedup
namespaces and permanent duplicate documents. Added to Phase 0.
EC-3: RSS entries with no id/link/title → NULL external_id → unbounded re-ingest. Fixed with
sha256 fallback + skip-if-nothing-found.

## Deferred (with rationale)

- A12: Env var names for config additions — LOW; documented in comments, not blocking.
- EC-9: CLI + worker poll race → medium risk, guarded by pre-flight SELECT + IntegrityError.
- EC-12: Same message in two folders, no Message-ID → separate documents. Content-hash dedup is a future improvement.
- R11–R14: Operational limitations documented in risk table.

## Carryover artifact

`tester_edge_cases.json` — 9 scenarios for main Claude to seed Stage 4 TDD.
All CRITICAL/HIGH edge cases are represented.

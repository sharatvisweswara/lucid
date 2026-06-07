# Personal Streams — STATUS

## Summary

All phases complete. RSS and IMAP email ingestion is fully implemented and tested.

## Phase completion

| Phase | Description | Status | Tests | Commit |
|---|---|---|---|---|
| 0 | Schema, config, worker setup | Done | 7 | 058fcb3 |
| 1 | RSS acquire, stream service | Done | 25 | e716dbd |
| 2 | Feed CLI (add/list/remove/poll/reset-cursor) | Done | 9 | a037d1e |
| 3 | Worker tasks (scheduler_tick, poll_stream, ingest_email_message skeleton) | Done | 5 | 8ad357a |
| 4 | Feed CLI fixes (backfill default, single-fetch on add) | Done | — | 3f827f7 |
| 5 | MCP tools (add_feed, list_feeds, remove_feed) | Done | 8 | c4b7735 |
| 6 | IMAP acquire adapter, poll_email_stream, disable_stream_immediately | Done | 12 | 095baa6 |
| 7 | Mailbox CLI, list_mailboxes MCP tool | Done | 8 | 095baa6 |

**Total tests: 119 passed** (74 new for personal-streams + 45 pre-existing)

## Key design decisions

- **Cursor safety**: RSS cursor advances after all entries processed (crash idempotent); IMAP cursor advances per-UID after deferring task (crash-safe, no duplicate deferrals)
- **Auth failure path**: `disable_stream_immediately` (no `consecutive_failures` increment) → prevents account lockout; transport failures use `record_stream_failure` (threshold 5)
- **Credentials**: stored in OS keyring only; `secret_ref` in Postgres is the keyring service name; MCP surface never accepts passwords
- **SSRF**: `_assert_public_host` / `_assert_public` checked at both subscription time AND poll/connect time (DNS-rebinding protection)
- **ingest_email_message**: re-fetches RFC822 at execution time from UID stored in job args (no tmp_path in Postgres)
- **Dedup**: partial unique index `uq_documents_stream_external` on `(stream_id, external_id) WHERE stream_id IS NOT NULL`; pre-flight SELECT + race-condition recovery via IntegrityError catch

## What's not included

- Calendar stream ingestion (Phase 4 of original roadmap)
- Full-text search over email bodies (handled by existing chunk/embed pipeline once ingest_email_message executes)
- Attachment ingest trigger (extract_attachments is implemented; wiring it to ingest_and_process is deferred to a follow-up)

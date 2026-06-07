# Phase 6 — IMAP Acquire Adapter: Evidence

## What was implemented

### `src/hermione/ingest/streams/imap.py`
- `_assert_public_host(host)` — SSRF guard at IMAP connect time (not just subscription time), blocks RFC1918/loopback/link-local via `socket.getaddrinfo`
- `connect_imap(config, password)` — `aioimaplib.IMAP4_SSL` connect + login; raises `PermissionError` on auth failure so callers can distinguish auth vs transport errors
- `poll_imap_mailbox(conn, mailbox, cursor)` — SELECT → extract UIDVALIDITY → UID SEARCH; resets cursor when UIDVALIDITY changes; returns `(uids, new_uidvalidity, new_highest_uid)`
- `external_id_for_message(msg, uid, uidvalidity)` — prefers Message-ID header, falls back to `uidvalidity:uid`
- `acquire_email_message(raw_rfc822, stream_id, uid, uidvalidity)` — parses RFC822, prefers `text/plain` body over `text/html`, returns `AcquiredContent`
- `extract_attachments(msg, max_bytes)` — PDF and DOCX only; skips oversized

### `src/hermione/streams/service.py`
- `disable_stream_immediately(stream_id, reason)` — sets `enabled=False` + `last_error` without touching `consecutive_failures`; used for auth failures to prevent account lockout
- `poll_email_stream(stream)` — keyring lookup → `connect_imap` → per-mailbox `poll_imap_mailbox` → defer `ingest_email_message` per UID → advance cursor per-message (crash-safe)

### `src/hermione/workers/streams.py`
- `ingest_email_message` task body filled in: re-fetches RFC822 via IMAP at execution time (no tmp_path in job args), calls `acquire_email_message` + `ingest_stream_item`; `PermissionError` → `disable_stream_immediately` (NOT `record_stream_failure`)
- `poll_stream` wired to call `poll_email_stream` for `StreamKind.email`

## Security invariants

- Passwords never written to Postgres or logs (`secret_ref` stores keyring service name only)
- `disable_stream_immediately` never increments `consecutive_failures` (auth failure ≠ transport failure)
- SSRF guard runs at connect time, not just subscription time, blocking DNS-rebinding attacks

## Test run

```
.venv/bin/pytest tests/test_imap_acquire.py -v
12 passed
```

All 12 imap_acquire tests: external_id, acquire body preference, acquire meta, acquire empty body, extract attachments, poll UIDVALIDITY unchanged/changed/no-new-messages.

Full suite: **119 passed**.

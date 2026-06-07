# Phase 7 — Mailbox CLI and MCP Tool: Evidence

## What was implemented

### `src/hermione/cli/app.py` — `mailbox_app` sub-CLI
- `mailbox add <username> <host> [--port] [--mailboxes] [--password]`
  - SSRF guard via `_assert_public_host` before any DB writes
  - Stores password in OS keyring under `hermione:imap:<host>` service
  - Stream config stores `secret_ref` (keyring service name) — no secret in Postgres
  - `--password` option with `hide_input=True`; can be prompted interactively
- `mailbox list` — table of email streams (host, mailboxes, enabled, failures, last polled)
- `mailbox remove <stream_id>` — deletes stream, retains documents
- `mailbox reset-cursor <stream_id>` — clears UID cursor for re-fetch

### `src/hermione/mcp/server.py` — `list_mailboxes` tool
- Returns ID, host, username, mailboxes, enabled status, failure count per stream
- No passwords returned; they are OS keyring-only

## Security invariants

- MCP surface never accepts a password (only `list_mailboxes` tool; no `add_mailbox` MCP tool)
- Credential entry is CLI-only, written directly to the OS keyring
- `secret_ref` in stream config is the keyring service name, not the credential itself

## Test run

```
.venv/bin/pytest tests/test_mailbox_cli.py -v
8 passed
```

Tests: add stores keyring entry, add rejects private host (real SSRF guard), duplicate handled, list shows entries, list empty, remove, remove invalid ID, reset-cursor.

Full suite: **119 passed**.

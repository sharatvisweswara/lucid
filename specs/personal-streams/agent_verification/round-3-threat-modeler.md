# Threat Modeler Review — Round 3

Feature: personal-streams
Iteration: 3

## Prior findings verdict

### TM-8 (MEDIUM) — tmp_path in procrastinate job args
**Verdict: FIXED**

Evidence: The architecture diagram now shows `ingest_email_message(stream_id, mailbox, uid, uidvalidity)` with the explicit note "no tmp_path". Phase 3 step 1 states the task "Eliminates tmp_path from job args (no path serialized into Postgres, no cross-restart fragility)." The Decisions section at the bottom of README.md confirms: "`ingest_email_message` task passes only `(stream_id, mailbox, uid, uidvalidity)` — no tmp_path in Postgres." Attachment temp files are now created and cleaned up entirely within the task's execution scope, never externalised into job args.

### TM-9 (MEDIUM) — DNS rebinding bypasses single-point SSRF guard
**Verdict: FIXED**

Evidence: Phase 1 `fetch_feed` spec (step 2) now states: "SSRF guard runs at fetch time (not just at subscription time): resolves hostname, validates resolved IP is not RFC1918/loopback/link-local. Also guards against DNS rebinding." The Decisions section confirms: "SSRF guard runs at subscription time AND at each fetch — guards against DNS rebinding. Applies to `add_feed` MCP tool, `hermione feed add` CLI, and `fetch_feed` in `rss.py` before opening the connection." The dual-guard closes the rebinding window.

## New findings

No new findings. All trust assumptions I could identify across the two prior rounds are now addressed in the plan. The design correctly:

- passes no filesystem paths across the Postgres task-queue boundary
- re-validates resolved IPs at every HTTP connection, not only at subscription time
- stores IMAP credentials only in the OS keyring, referenced by opaque UUID path
- sanitizes auth error strings before writing to `last_error`
- applies a context marker to email content before LLM calls
- strips Markdown metacharacters from feed titles in MCP responses
- bounds attachment sizes and cleans up temp files in try/finally

## Verdict

**approved** — no open critical or high findings remain from the threat-model perspective.

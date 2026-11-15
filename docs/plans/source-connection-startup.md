# Validate source setup and start the first sync

User request: 2026-11-15, during the macOS UX walkthrough. Adding a source,
especially email, must validate its setup and begin syncing immediately.
Priority: P0 workflow repair within the existing supported source set.

## Required behavior

- Validate connection/authentication and selected resources before reporting
  successful setup. Email checks include bounded IMAP authentication and access
  to configured mailboxes, without downloading message bodies for validation.
  Preserve TLS verification and the selected Starred/Flagged capture policy.
- Failed validation returns an actionable, sanitized error and keeps the setup
  form available to correct/retry. Do not leave an enabled broken source or an
  orphan encrypted secret. Never log credentials, source content or raw provider
  responses. Do not hold a database transaction across network validation.
- Successful setup persists encrypted credentials and immediately queues the
  first durable background sync, using the normal deduplication/locking path.
  Do not wait for the periodic scheduler or execute full ingestion in the create
  HTTP request. A queue failure must not be shown as a successfully started sync.
- Make the UI distinguish connection validation, sync queued/running and
  failure. Refresh source/inbox state as the first sync progresses; prevent
  accidental double submission and support correction/retry.
- Apply consistent behavior to the existing RSS/GitHub/Jira source setup paths
  where supported. Slack OAuth remains inactive until required channel selection
  and explicit activation are complete; activation is the first-sync boundary.
  Do not implement new source types or weaken Slack's release/capacity gate.

## Validation and delivery

Add meaningful backend and frontend regressions for invalid credentials or
mailbox, timeout/unreachable provider, successful immediate queueing, deduplication,
queue failure, disabled/incomplete setup and user-visible retry/progress. Use
deterministic provider doubles and a dedicated isolated test database; no real
email, paid providers, user sources or shared database resets. Verify the actual
setup flow in a browser with local doubles. Update this plan and the roadmap
after verification, retaining unexecuted live-provider acceptance explicitly.

The current installed app/backend remain available for the user's walkthrough.
Do not overwrite or restart them while implementation is underway. Coordinator
will review the committed result before updating those artifacts.

## Implementation and verification — 2026-11-15

- [x] User-facing HTTP RSS/email/GitHub/Jira setup and MCP RSS validate before
  persistence; CLI commands use the HTTP setup paths. Bare `create_stream`
  remains a network-free persistence helper for internal callers.
- [x] Email uses verified TLS/authentication and read-only, correctly encoded
  mailbox `EXAMINE`, with an overall deadline and connection-task/transport
  cleanup on failure, timeout and cancellation. No validation message-body reads.
- [x] Source, encrypted secret and native initial poll commit in one Postgres
  transaction through Procrastinate's external psycopg connection support.
  Scheduler/setup share queueing-lock deduplication; failed enqueue rolls back
  everything and supports form retry. Worker guards skip disabled/incomplete
  sources, and unexpected poll failures leave safe observable failure state.
- [x] Slack OAuth persists disabled immediately; validated explicit channel
  activation and its first native job commit together. Existing release gates
  and capture/privacy defaults are preserved.
- [x] Command Center pending/error/retry/double-submit handling, visible
  queued/running/completed/failed status, and source/inbox/Library refresh.
- [x] Deterministic isolated-Postgres backend regressions, frontend regressions,
  TypeScript/lint checks (199 backend and 201 frontend tests passed), and
  standalone Orca embedded-browser verification with
  provider/indexing doubles. Browser proved auth failure/retry, queued → native
  worker running → complete, one flagged item visible in Library, one skipped
  message without a body fetch, and all validation connections closed.
- [ ] Live-provider acceptance: explicitly authorized disposable IMAP account
  (TLS, app-password and actual mailbox access), RSS redirect/provider behavior,
  GitHub/Jira access/permission quirks. No live source connections were made.
- [ ] Slack real-workspace/privacy/rate-limit/capacity release acceptance remains
  in its existing plan; this implementation does not close that gate.

Keep this plan active until live-provider acceptance is verified. The local
implementation is complete; the installed walkthrough application/backend were
not changed. Operational instructions and a repeatable isolated fixture are in
`docs/guides/source-setup.md`. Local browser screenshots and evidence are retained
under `.e2e-artifacts/source-connection-2026-11-15/` (ignored by git).

The exact commands, results, implementation provenance and remaining acceptance
are recorded in `docs/history/source-connection-verification-2026-11-15.md`.

Coordinator review and the retained-history correction passed the final combined
suite: 752 backend tests with 2 opt-in skips. Native desktop and full frozen
Linux/arm64 backend/web builds were verified and then installed after explicit
restart approval. The native app relaunched and the API, worker and browser
runtime passed readiness, source-status and exact-image checks. Private operator
configuration and existing data/cache volumes were preserved. These local
checks do not replace the live-provider acceptance above.

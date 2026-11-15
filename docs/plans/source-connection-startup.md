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

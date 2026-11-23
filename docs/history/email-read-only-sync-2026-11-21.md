# Preserve unread state during IMAP body acquisition

On 2026-11-21, three full-message reads were changed to request `BODY.PEEK[]`. Ordinary all-mail polling and the queued single-message worker fetch by UID. Manual admission of a quarantined message without retained bytes searches by Message-ID, then fetches the body and UID. Selective capture already used `BODY.PEEK[]`.

IMAP defines the `RFC822` fetch item as a full-body read that implicitly sets the persistent `\Seen` flag. `BODY.PEEK[]` retrieves the same complete message without setting that flag. The server labels the returned literal `BODY[]`, and the existing client consumes its raw bytes. Mailbox selection, cursor advancement, triage, attachments and logout use their existing code paths. [RFC 3501, FETCH](https://datatracker.ietf.org/doc/html/rfc3501#section-6.4.5)

## Offline verification

All 49 focused tests passed. The protocol double models an ordinary full-body read marking an unread message as seen, including an unread message already flagged. The tests cover byte-for-byte message delivery, duplicate suppression, cursor advancement after a failed fetch, propagation of cancellation, logout, queued attachment delivery and manual re-acquisition. The existing IMAP acquisition tests also passed. Ruff lint and format checks passed on the five Python files touched.

The following command uses the local environment, a placeholder database address, mocked storage boundaries and simulated IMAP responses. It skips the repository-wide database setup fixture.

```sh
HERMIONE_ENV_FILE=/dev/null DATABASE_URL=postgresql+psycopg://fixture:fixture@127.0.0.1:1/unused \
  .venv/bin/python -m pytest -q --noconftest \
  tests/test_readonly_email_fetch.py \
  tests/test_stream_workers.py::test_ingest_email_message_processes_attachments \
  tests/test_imap_acquire.py
```

## Installation status

The coordinator installed the fix in the local walkthrough API and worker on
2026-11-21. Backend image `sha256:bb5b2c97b906ab00690b52cba4736f67063c023310fda0401a391737386c69cf`
layers the three changed files over the existing backend. An exact source
comparison verified that only the three fetch commands differ from the running
baseline, and an offline container verified all three source hashes. No package
installation, image publication or database migration was needed.

Only the backend image selection in the private deployment's `release.env`
changed. The previous selection was retained for rollback. API and worker were
recreated; Postgres, web, credentials, capture strategy and stream cursor were
preserved. Readiness returned successfully with a fresh worker heartbeat.

The existing email source had automatically disabled itself after five DNS
failures. Public DNS and verified TLS connectivity succeeded before re-enabling
it. Normal scheduled polling resumed with the existing capture-all policy and
one-hour interval. Activity showed new messages passing embedding and summary
steps, and the ready email corpus grew from 33 to 47 during observation. The
poll was still running at that checkpoint; this is progress evidence, not a
claim that the backlog finished or that a live mailbox-flag audit was performed.

The subsequent checkpoint confirmed the catch-up poll completed, with 61 ready
email documents and zero consecutive source failures. The source remains enabled
on its existing hourly interval. No live mailbox-flag audit was performed.

Runtime receipts and the rollback copy are in the owner-only local directory
`/private/tmp/hermione-readonly-image-20261121`. The separate real-email model
benchmark initially paused after automatic approval review blocked its upload.
The user subsequently approved the fixed initial 33-message cloud payload; the
[comparison completed separately](../future/real-email-extraction-benchmark-2026-11-21.md).

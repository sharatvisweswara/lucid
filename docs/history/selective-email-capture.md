# Selective email capture — shipped implementation record

## Status

Shipped and verified on current `origin/main` at `5aec5ff` (2026-08-15). This
record covers SHA-33 v1 only: email capture selected by the standard IMAP
`\Flagged` flag, including eventual ingestion when a previously skipped message
is later flagged.

The implementation landed in main through the following feature and merge
commits:

| Commit | Delivered scope |
|---|---|
| `79d04a4` / `1b56632` | Selective-capture schema, typed configuration, ledger states, and state invariants |
| `1fd1086` / `175cc45` | Metadata-only IMAP discovery, fallback identity, UID-budget and resync handling |
| `c81cc81` / `685264b` | Durable ledger reconciliation, flagged admission, retries, fairness, and identity semantics |
| `a73df9e` / `b26dfe3` | API, setup, Settings status, explicit Capture all transition, and accessible controls |
| `d01d6f9` / `69400f1` | Deterministic backend integration and real-stack API/worker/web/Playwright coverage |

Verification is deliberately bounded to that shipped scope. The backend suite
uses a real test database, the real IMAP adapter, and a stateful fake IMAP
connection while mocking the expensive processing boundary; it proves the
unflagged → skipped → flagged → indexed transition, retries, fairness, and
identity behavior. The real-stack E2E run uses the repository's disposable
Postgres, API, worker, Vite app, and Playwright browser with seeded data; it
proves setup/settings persistence, safe capture status, the explicit Capture
all confirmation, and backlog messaging. It does not exercise a live mailbox
or a real external AI service.

Starred / Flagged is the default for new and existing streams without
`email_capture`; Capture all is explicit opt-in. Only standard IMAP `\Flagged`
is supported in v1. Richer rules such as labels, folders, colors, keywords,
Boolean combinations, provider APIs, and classifier labels remain deferred.

## User outcome

A user can connect an IMAP mailbox and choose **Starred / Flagged** or explicitly
opt into **Capture all mail**. Starred / Flagged is the default for both new
streams and existing streams whose configuration lacks `email_capture`. In the
default mode Hermione watches the configured mailboxes, remembers messages that
are not flagged, and ingests a message once the standard IMAP `\Flagged` flag
appears. The user does not need to re-send, forward, or manually import it.

Selective capture is monotonic: once `\Flagged` causes a message to be
admitted, later removing the flag does not delete, archive, or reprocess the
Hermione document. The external mail client remains the place where the user
expresses capture intent; Hermione remains a read-only IMAP client.

## Scope

- Add a provider-neutral selective-capture policy to email stream configuration.
  Starred / Flagged is the default for missing configuration; capture-all is
  available only through explicit opt-in.
- Support only the standard IMAP `\Flagged` system flag, presented as
  **Starred**. No color UI is part of v1.
- Record messages that are not flagged without downloading their body,
  creating a document, or invoking triage/enrichment.
- Recheck skipped messages under a bounded, fair polling budget and reopen them
  when `\Flagged` appears.
- Preserve one ledger row and at most one document per
  `(stream_id, external_id)`. When `Message-ID` is present, mailbox copies and
  moves share that identity; without it, each mailbox/UID namespace is a
  deliberately separate identity rather than a potentially unsafe merge.
- Add strict API contracts and web setup/settings controls for the two policies.
- Add deterministic backend, web, and real-stack UI coverage without relying on
  a live mailbox or external AI service.

## Current implementation constraints

The plan deliberately extends the code that exists rather than designing a
parallel stream system.

| Current area | Evidence and constraint |
|---|---|
| Email discovery | `poll_imap_mailbox()` in `src/hermione/ingest/streams/imap.py` tracks `UIDVALIDITY` plus `highest_uid` and returns only newly observed UIDs. It cannot see a flag change on an older UID. |
| Poll orchestration | `_poll_email_stream()` in `src/hermione/streams/service.py` fetches full `RFC822` content before deriving `external_id` or deciding admission. It calls `ledger_entry_exists()` and permanently skips every existing ledger row. |
| Identity | `external_id_for_message()` prefers `Message-ID` and currently falls back to `UIDVALIDITY:UID`. Because both values are mailbox-scoped, that fallback can collide across watched mailboxes and must be replaced. The unique `(stream_id, external_id)` constraints on `documents` and `stream_triage_ledger` stay in place. |
| Triage ledger | `StreamTriageLedger` currently has `indexed`, `quarantined`, and `rejected` dispositions. It has no state for “not selected yet” or for durable ingest retry after a flag match. |
| Mutable-item support | `source_version`, `content_hash`, and `last_ingested_at` support GitHub/Jira content changes. Email flag metadata must not be written into `content_hash` or trigger `upsert_stream_item()`. |
| Stream configuration | Non-secret connector settings live in `streams.config`; credentials are referenced by `secret_id` and encrypted through `src/hermione/secrets.py`. The stream API filters secret-shaped config keys. |
| Workers | `scheduler_tick` and `poll_stream` already provide queueing locks and dispatch email polls through the shared service. No new scheduler or queue is needed. |
| Web setup | The API and typed data-client seam can create email streams, and Settings lists them. The Command Center currently renders only the RSS connector even though `useAddEmailStream()` exists. |
| End to end | `task e2e` already provides disposable Postgres, fake AI, local fixtures, API, worker, Vite, and Playwright. It has no IMAP fixture today. |

## Settled product and data semantics

### Capture policy is separate from stream presentation mode

`StreamMode.inbox` versus `StreamMode.capture` decides whether an indexed
document appears in the Inbox. It does not decide which remote messages are
admitted. Selective email capture is a separate email acquisition policy stored
under `streams.config.email_capture`.

The two supported strategies are:

| Strategy | Behavior |
|---|---|
| `starred` | Fetch only minimal identity/flag metadata first. An unflagged message becomes recheckable; `\Flagged` is an explicit user signal that admits it. This is the default when configuration is absent. |
| `all` | Explicit opt-in. Fetch each newly discovered message and run the existing email triage/admission path. |

This distinction avoids overloading `StreamMode.capture`, whose existing meaning
is “Library-only rather than Inbox-visible.”

### The Starred / Flagged signal is authoritative admission

In `starred` strategy, `\Flagged` is an explicit user decision to capture. It
therefore bypasses the email triage admission verdict: Hermione must not
quarantine or reject a message that the user explicitly marked for capture. The
ledger records the standard flag in
`decided_by_rule` and `signal_snapshot`; the normal document pipeline still
performs normalization, email cleanup, attachment handling, summarization,
embedding, entity extraction, and relationship extraction.

The existing classifier-driven triage flow remains unchanged for `all`
strategy. Automated triage labels for Starred / Flagged-captured mail are a
non-goal of this plan; the flag is provenance, not the `urgent`/`needs-reply`
label classifier.

### Ledger state machine

Extend `TriageDisposition` with two values instead of treating an unflagged
message as `rejected`:

| State | Meaning | Document | Rechecked automatically | Exit |
|---|---|---:|---:|---|
| `skipped` | Seen in Starred / Flagged mode, but `\Flagged` does not currently match. | no | yes | `pending` when `\Flagged` matches |
| `pending` | `\Flagged` matched and capture intent is durable, but body ingest has not completed. | no until success | retry only | `indexed` after successful ingest |
| `indexed` | The document exists. Capture is complete. | yes | no | terminal for this feature |
| `quarantined` | Existing all-mail triage review state. | no | no | existing manual admit/reject flow |
| `rejected` | Existing terminal all-mail triage decision. | no | no | existing manual undo behavior where supported |

Transitions are monotonic for selective capture:

```text
unseen + unflagged      -> skipped
unseen + \Flagged       -> pending -> indexed
skipped + unflagged     -> skipped
skipped + \Flagged      -> pending -> indexed
pending + ingest error  -> pending (retry with backoff)
indexed + flag change   -> indexed (no delete or re-enrichment)
```

Once a row becomes `pending`, removing `\Flagged` does not cancel it. This makes
the observed user intent durable across worker crashes, temporary provider
errors, and a quick star/unstar sequence.

### Identity and content-hash rules

- Continue to derive `external_id` from `Message-ID`, capped exactly as today.
  Fetch only the `Message-ID` header plus UID/flags for a newly observed message;
  do not fetch the MIME body merely to establish identity.
- Replace the unsafe `UIDVALIDITY:UID` fallback with this versioned,
  mailbox-safe format:

  ```text
  imap-fallback:v1:<base64url(canonical_mailbox_utf8), no padding>:<uidvalidity>:<uid>
  ```

  `canonical_mailbox_utf8` is the UTF-8 encoding of the mailbox name after
  Unicode NFC normalization; the case-insensitive IMAP name `INBOX` is
  canonicalized to uppercase, while every other mailbox remains exact and
  case-sensitive. Validate the normalized mailbox at no more than 255 UTF-8
  bytes so the versioned id remains below the existing 512-character cap.
  Base64url makes delimiters and non-ASCII names unambiguous and stable across
  config parsing, `SELECT`, cursor keys, locations, and identity derivation.
- Change `external_id_for_message()` to require the canonical mailbox identity
  alongside UID and UIDVALIDITY, and make every polling/acquisition call site
  use the same helper. Never derive a selective fallback id without mailbox.
- Do not try to match a no-Message-ID message across mailboxes or UIDVALIDITY
  epochs with subject/sender/date heuristics. A move/copy or UIDVALIDITY reset
  can therefore produce a separate ledger row and document for such a message;
  that is safer than merging unrelated messages that happen to reuse a UID.
- Keep the unique constraints on both `documents` and the ledger. Continue to
  use `ingest_stream_item()`, not `upsert_stream_item()`, when materializing an
  email body.
- Do not put flags or a signal fingerprint into
  `content_hash`. A signal change is an admission event, not a content change,
  and must never clear/rebuild chunks or re-run the LLM for an indexed message.
- Do not overload `source_version`. Per-location IMAP UIDs and flags belong to
  the location records below; mutable-source `source_version` semantics stay
  unchanged for GitHub/Jira.

## Provider-neutral configuration

Add strict Pydantic/domain models for this JSON shape and reject unknown
strategies, invalid limits, and control characters in mailbox values:

```json
{
  "host": "imap.example.com",
  "port": 993,
  "username": "ada@example.com",
  "mailboxes": ["INBOX", "Knowledge"],
  "email_capture": {
    "strategy": "starred",
    "initial_backfill_count": 20
  }
}
```

Rules:

- `email_capture` absent means `{strategy: "starred"}`. This default applies to
  new streams and existing streams whose config predates this field.
- `starred` maps only to the standard IMAP system flag `\Flagged`. There is no
  keyword, label, folder, color, or rule-combination configuration in v1.
- `all` is accepted only when explicitly selected by the user or an explicit
  API/configuration update; it is never the missing-config default.
- `mailboxes` remains the discovery scope. Flag changes outside the watched
  union are intentionally not observed.
- Add one tested mailbox quoting/encoding helper and use it for both `SELECT`
  and metadata fetches; the current adapter passes mailbox strings directly to
  `conn.select()` and has no shared encoding helper yet.
  The helper must also return the canonical mailbox string used by cursor,
  location, and fallback-identity code; wire encoding must not create a second
  logical spelling of the same mailbox.
- `initial_backfill_count` defaults to `settings.stream_backfill_count` (20),
  accepts `0..500`, and limits only first-time discovery. It does not cap later
  fair rechecks of rows Hermione already recorded.

Keep operational budgets in application settings rather than exposing them in
the basic UI:

| Setting | Default | Hard cap | Purpose |
|---|---:|---:|---|
| `imap_new_metadata_batch_size` | 200 | 1000 | New UID/header records processed per mailbox poll. |
| `imap_signal_recheck_batch_size` | 200 | 1000 | Oldest skipped locations whose flags are refreshed per poll. |
| `imap_capture_batch_size` | 20 | 100 | Pending messages whose full bodies may be fetched/ingested per stream poll. |

## Schema and migration

Create one additive Alembic migration after the current head.

### Ledger changes

1. Add PostgreSQL enum values `skipped` and `pending` to
   `triagedisposition`; mirror them in `TriageDisposition`.
2. Add nullable/defaulted fields to `stream_triage_ledger`:

| Field | Type | Purpose |
|---|---|---|
| `signal_snapshot` | JSONB nullable | Last evaluated `{matched, flag}` decision; contains no body or credentials. |
| `last_signal_checked_at` | timestamptz nullable | Fair recheck ordering and user-visible freshness. |
| `signal_matched_at` | timestamptz nullable | Audit timestamp for the `skipped -> pending` edge. |
| `capture_attempts` | integer not null default 0 | Per-message full-body/ingest retry count. |
| `capture_last_error` | text nullable | Sanitized, bounded last item-level error. |
| `next_capture_retry_at` | timestamptz nullable | Exponential retry eligibility. |

Index `(stream_id, disposition, last_signal_checked_at)` for fair skipped scans
and `(stream_id, disposition, next_capture_retry_at)` for pending retries.

`last_ingested_at` must be set only after a document is successfully built; fix
`write_ledger_entry()` so creating/updating a skipped or pending row does not
claim that it was ingested.

### Normalized IMAP locations

Add `email_message_locations` rather than appending mailbox copies to
`message_ref` JSON. One `Message-ID` can appear in several folders with
different UIDs, and those locations change independently.

| Field | Type | Purpose |
|---|---|---|
| `id` | bigint PK | Row identity. |
| `ledger_id` | bigint FK, cascade | Canonical message/decision row. |
| `stream_id` | UUID FK, cascade | Efficient stream-scoped polling and uniqueness. |
| `mailbox` | text | Canonical logical mailbox identity (NFC, with `INBOX` uppercased) used by locations, cursor keys, and fallback ids; wire encoding exists only at the adapter boundary. |
| `uidvalidity` | bigint | Namespace for `uid`. |
| `uid` | bigint | Provider UID within mailbox/UIDVALIDITY. |
| `flags` | text array, not null default `{}` | Last observed IMAP flags, including whether `\Flagged` is present. |
| `present` | boolean not null default true | Whether the location still existed at its last refresh. |
| `last_seen_at` | timestamptz not null | Last discovery/refresh that returned this location. |
| `last_checked_at` | timestamptz not null | Fair metadata recheck ordering. |

Enforce unique `(stream_id, mailbox, uidvalidity, uid)`, index `ledger_id`, and
index `(stream_id, present, last_checked_at)`. Validate in the service that the
location stream matches its ledger stream.

`message_ref` remains the quarantine re-fetch mechanism for the existing
all-mail triage flow. New Starred / Flagged rows retain no subject, sender, body, or
attachment data before capture.

### Migration/backfill policy

- Do not reinterpret existing `indexed`, `quarantined`, or `rejected` ledger
  rows. In particular, an old triage rejection is not silently converted into
  a selective skip.
- Do not create location rows for already indexed documents; indexed rows never
  need signal rechecking.
- Existing email streams with no `email_capture` config use the Starred / Flagged
  default. They do not silently retain the former capture-all behavior.
- Leave historical `UIDVALIDITY:UID` external ids untouched: the stored rows do
  not reliably contain the mailbox needed for a safe bulk rewrite. New
  discoveries always use `imap-fallback:v1`. A later cursor reset may rediscover
  a historical no-Message-ID message under the new id and create a separate
  item; do not risk cross-mailbox conflation by guessing a migration mapping.
- Applying the Starred / Flagged default affects future discovery and creates
  new skipped rows from the configured bounded backfill. It does not download
  historical bodies.
- Changing `starred -> all` explicitly promotes skipped rows with a present
  location to `pending` under the same capture budget; unavailable rows remain
  skipped until rediscovered. The Settings UI must warn and require
  confirmation because this can ingest a backlog.

## IMAP polling design

### Metadata record

Replace the UID-only adapter return with a typed metadata record containing:

```text
mailbox, uidvalidity, uid, message_id | null, flags
```

`mailbox` is always the canonical logical identity defined above, never a
provider wire-encoded spelling. Persist that exact value in the location row,
use it as the cursor key, and pass it unchanged to
`external_id_for_message()` when `message_id` is absent.

For new messages use a metadata-only IMAP fetch equivalent to:

```text
UID FETCH <set> (UID FLAGS BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)])
```

`BODY.PEEK` is required so Hermione does not mark mail as read. Full `RFC822`
is fetched only for a claimed `pending` row.

### One poll, in order

Under the existing `stream_poll_lock`:

1. Resolve the encrypted secret and connect with the existing public-host/TLS
   checks. Authentication failure still disables immediately; transport failure
   still increments the stream failure counter.
2. Build the watched mailbox set from configured `mailboxes`.
3. Drain due `pending` retries first, up to `imap_capture_batch_size`, so a large
   discovery backlog cannot starve messages the user already marked.
4. For each watched mailbox, discover new UIDs up to
   `imap_new_metadata_batch_size`. Fetch only UID, flags, and Message-ID; derive
   the canonical `external_id` using Message-ID or the versioned canonical
   mailbox/UIDVALIDITY/UID fallback; transactionally upsert the ledger plus
   location.
5. Evaluate `\Flagged` over all currently present locations for that ledger
   row. Write `skipped` when no present location is flagged or atomically claim
   `pending` when one is flagged.
6. Select the oldest `skipped` locations by `last_checked_at`, up to
   `imap_signal_recheck_batch_size`, group them into bounded UID sets per
   mailbox/UIDVALIDITY, and fetch `(UID FLAGS)` only. Mark missing UIDs
   `present=false`, update returned flags/timestamps, and re-evaluate the parent
   ledger row across all present locations.
7. Drain newly claimed `pending` rows with any remaining capture budget. For
   each, choose a present location, fetch full RFC822, run
   `acquire_email_message()`, `ingest_stream_item()`, and
   `ingest_email_attachments()`, then transition to `indexed` in the ledger.
   Before ingest, add safe provenance to `AcquiredContent.meta`: the matched
   `\Flagged` provenance and the mailbox used for capture. Do not copy the
   credential or the complete remote flag set into the document.
8. Persist mailbox cursors and one structured poll summary, then call
   `record_stream_success()` only if stream-level discovery/recheck completed
   without a connection/mailbox error.

### Cursor and crash safety

Keep cursor state per mailbox, but extend it to make bounded work resumable:

```json
{
  "INBOX": {
    "uidvalidity": 123,
    "highest_uid": 900,
    "pending_metadata_uids": [877],
    "resync": null
  }
}
```

- Advance `highest_uid` only after a UID has either produced a metadata record
  or been placed in the bounded `pending_metadata_uids` retry list. Do not lose
  a header-fetch failure merely to let later UIDs proceed.
- A full-body failure is independent of the mailbox cursor because the ledger
  is already `pending`; it is retried from a recorded location.
- On a brand-new mailbox, inspect only the newest `initial_backfill_count`
  messages and then continue incrementally.
- On a `UIDVALIDITY` change for a known mailbox, mark old locations stale and
  start a newest-first, metadata-only resync over the mailbox under the same
  per-poll batch budget. Store resync progress in the cursor so all surviving
  skipped messages are eventually rebound without fetching bodies or blocking
  new arrivals.
- A destination mailbox's normal new-UID discovery detects folder moves/copies.
  When Message-ID is present, it attaches the new location to the existing
  ledger row, so a `\Flagged` state at any present location can reopen the row
  without creating a second document. Without Message-ID, the destination
  location gets its own mailbox-safe fallback id and may become a separate item.

Do not require IMAP CONDSTORE/QRESYNC in v1. Re-fetching flags for a bounded set
of known skipped UIDs is portable, cheap, fair, and sufficient for eventual
detection. Capability-based MODSEQ optimization can be added later without
changing the ledger contract.

### Atomic claim and idempotency

Add service functions with explicit transaction boundaries rather than building
state transitions through generic `write_ledger_entry()` calls:

- `upsert_email_metadata(...)` locks the matching ledger row, upserts the
  location, evaluates signals, and returns `skipped`, `claimed_pending`, or
  `already_terminal`.
- `claim_due_email_captures(stream_id, limit)` uses `FOR UPDATE SKIP LOCKED` and
  returns due pending rows. The stream advisory lock is the normal serializer;
  row locks protect force-poll/recovery races.
- `complete_email_capture(ledger_id, document_id, signal_snapshot)` verifies the
  row is pending, writes `indexed` plus `document_id`, clears retry fields, and
  sets `last_ingested_at`.
- `fail_email_capture(ledger_id, error)` leaves the row pending, sanitizes and
  truncates the error with the existing `_sanitize_error()` policy, increments
  attempts, and schedules exponential backoff with jitter capped at 24 hours.

`ingest_stream_item()` and the database unique index remain the final race
barrier. If a worker crashes after document creation but before ledger
completion, the retry finds the existing document by `(stream_id, external_id)`,
returns its id without re-enrichment, and completes the same ledger row.

## API and web product flow

### Backend contracts

1. Add nested `EmailCaptureConfigModel` with `starred` and explicit `all`
   strategies to `src/hermione/api/schemas.py` and domain-level parsing shared
   by API and poller.
2. Extend `EmailStreamCreateRequest` with `email_capture`; store only the
   validated non-secret structure in `Stream.config`.
3. Add `PATCH /api/streams/{stream_id}/email-capture` with a dedicated request
   model. Reject non-email streams. This endpoint never accepts or returns a
   credential and does not permit arbitrary config replacement.
4. Keep `PATCH /api/streams/{id}` for enabled/interval/presentation mode only.
5. Add a safe `capture_status` object to email `StreamModel` responses:
   `strategy`, the safe Starred / Flagged or Capture all label, `skipped_count`,
   `pending_count`,
   oldest skipped check age, and most recent `signal_matched_at`. Compute counts
   with one grouped ledger query for the stream list, not per-row queries.
6. Continue filtering secret-shaped config keys and add response tests proving
   password/ciphertext/secret ids never appear.

MCP remains read-only for email credentials and does not gain capture-policy
mutation in this scope. `list_mailboxes` may display the safe strategy summary
once the shared response/service shape exists.

### Web setup and settings

- Add `email` to `ConnectorKind` and render an Email connector in the Command
  Center. Reuse `useAddEmailStream()` and add accessible fields for host, port,
  username, password, watched mailboxes, and capture strategy.
- Present exactly two accessible choices: **Starred / Flagged** (selected by
  default) and **Capture all mail** (explicit opt-in). Explain that Starred /
  Flagged uses only the standard IMAP `\Flagged` system flag.
- Use proper labels/fieldsets/legends, announce validation and submission errors,
  preserve entered non-secret values after failure, clear the password field,
  and keep keyboard/focus order logical.
- In Settings > Sources, display the capture strategy on each email stream plus
  skipped/pending counts and recheck freshness. Add an **Edit capture mode**
  action using the dedicated endpoint.
- Warn before `starred -> all`: “This will capture the skipped backlog gradually.”
  The confirm action sends the explicit strategy change; cancel makes no request.
- A capture-mode edit never asks for or redisplays the stored password. Existing enable,
  Inbox-mode, Poll, and Remove controls remain unchanged.

## Failure, retry, and security behavior

- Preserve `disable_stream_immediately()` for authentication failures and
  `record_stream_failure()` for connection/mailbox failures. A malformed or
  unavailable individual message must not disable the whole stream.
- Retry pending captures independently with exponential backoff. Continue
  scanning other messages while one item is failing.
- Never store full RFC822, body previews, attachments, or subject/sender for a
  `skipped` row. Store only Message-ID or the canonical mailbox-safe fallback
  identity, mailbox/UID locator, flags, signal audit state, and timestamps.
- Use `BODY.PEEK` for header discovery and flags-only fetches for rechecks so
  Hermione does not alter `\Seen`.
- Keep the current public-host validation at every connection. TLS remains
  required; plaintext IMAP, certificate-bypass settings, OAuth/provider tokens,
  and mailbox writes (`STORE`, move, delete, mark-read) are out of scope.
- Validate mailbox values before they reach an IMAP command: reject CR, LF, NUL,
  and unbounded length. Use the IMAP client's quoting/encoding path rather than
  interpolating raw search commands.
- Do not log credentials, message subjects, bodies, or raw Message-IDs at info
  level. Poll summaries use counts; item diagnostics use ledger id/stream id and
  sanitized errors.
- Deleting a stream cascades its ledger and location rows while retaining and
  unlinking already indexed documents under the current `Stream` deletion
  contract.

## Observability

Emit one structured summary per stream poll with at least:

```text
new_metadata, skipped_new, rechecked, reopened, pending_retried,
indexed, metadata_fetches, body_fetches, missing_locations,
metadata_backlog, skipped_backlog, pending_backlog, item_errors
```

Log mailbox-level failures separately with stream id and mailbox, then surface
the existing `last_error`/failure count. The Settings capture status makes the
important trust signals visible without exposing message data: how many items
remain recheckable, whether marked messages are waiting to ingest, and how old
the least-recent recheck is.

The following invariants should be assertable in tests and useful as runtime
diagnostics:

- `skipped` and `pending` rows have no `document_id`.
- `indexed` rows have a `document_id` after selective capture completion.
- A selective skipped poll performs zero full-body fetches and zero AI calls.
- One external id maps to one ledger row and at most one document, regardless of
  location count.
- Signal changes never alter `content_hash` or reprocess an indexed document.

## Original implementation phases and validation targets

### Phase 1 — Schema, typed configuration, and state invariants

1. Add failing model/migration tests for new dispositions, ledger fields,
   location uniqueness/cascade, and the skipped/pending document-id invariants.
2. Add the Alembic migration and ORM model. Make downgrade expectations explicit:
   dropping the new table/columns is supported only before new-state data must
   be preserved; PostgreSQL enum value removal requires enum recreation and is
   not an in-place operational rollback.
3. Add pure, strict capture-config parsing and flag evaluation tests covering
   the missing-config `starred` default, explicit `all`, invalid values, and
   watched-mailbox handling.
4. Refine ledger write helpers so `last_ingested_at` reflects successful ingest,
   not any ledger update.

### Phase 2 — Metadata-only IMAP adapter

1. Extend scripted `aioimaplib` response fixtures in
   `tests/test_imap_acquire.py` first: parse batched UID/FLAGS/Message-ID,
  preserve `BODY.PEEK`, handle missing Message-ID, missing UIDs, standard IMAP
  flags, mailbox names, chunk limits, and UIDVALIDITY changes. Assert the exact
   `imap-fallback:v1` output for ASCII, Unicode, delimiter-containing, and
   case-insensitive `INBOX` names.
2. Return typed metadata records and resumable cursor progress from focused
   adapter helpers. Keep `acquire_email_message()` and attachment behavior
   unchanged.
3. Add newest-first initial backfill and resumable UIDVALIDITY metadata resync
   tests under exact budgets.

### Phase 3 — Ledger reconciliation and durable capture

1. Write service integration tests for ledger/location upsert and pure
   `\Flagged` evaluation before implementation.
2. Implement atomic metadata upsert, fair skipped-location selection, pending
   claim, completion, and failure/backoff helpers.
3. Refactor `_poll_email_stream()` into the ordered discovery/recheck/capture
   flow. Keep explicit `strategy=all` on the existing triage path and route
   only `strategy=starred` through the new metadata gate.
4. Cover the crash boundary where a document exists but the ledger remains
   pending; prove retry links the existing document and does not invoke
   enrichment again.
5. Add worker/scheduler regression tests proving the existing queueing lock,
   enable/disable behavior, attachment ingestion, and stream failure threshold
   still work.

### Phase 4 — API and accessible web setup/settings

1. Add API tests for selective create, safe response, dedicated update,
   non-email rejection, missing-config defaults, config validation, grouped
   capture status, and the confirmed `starred -> all` transition.
2. Extend the typed `DataClient`, HTTP client, mock client, hooks, and fixtures;
   add contract tests before UI wiring.
3. Add focused component tests for Email connector validation, the two capture
   modes, secret-field clearing, accessible controls, Settings summary/status,
   mode edits, and backlog warning. Do not add color UI or deferred controls.
4. Implement the Command Center Email connector and Settings editor without
   changing RSS/GitHub/Jira setup behavior.

### Phase 5 — Deterministic product validation

1. Add a stateful fake-connection integration fixture that exposes one message
   first without `\Flagged`, then with it. Against a real test database and
   mocked AI boundary, prove first poll creates only `skipped`, second poll
   reopens and indexes once, and third poll plus unstar causes no duplicate or
   reprocessing.
2. Add equivalent deterministic cases for duplicate Message-ID across
   mailboxes, distinct no-Message-ID messages with
   the same UIDVALIDITY/UID in different mailboxes, no-Message-ID move/copy
   separation, pending body-fetch failure/retry, recheck fairness, and
   UIDVALIDITY resync.
3. Extend Playwright's real API/web run with a seeded selective email stream to
   prove setup/settings persistence, safe config rendering, accessible capture
   status, edit flow, and the backlog confirmation. Keep the external flag edge
   in the backend integration fixture unless the repository later adopts a
   maintained local IMAP test server; do not add a production-only transport
   bypass merely for Playwright.
4. Run focused backend/web suites, the migration round-trip against disposable
   Postgres, `task e2e`, `task check`, and `git diff --check`.

## Deterministic acceptance matrix

| Scenario | Expected proof |
|---|---|
| Default policy | New and existing email streams without `email_capture` use Starred / Flagged; capture-all requires explicit opt-in. |
| Explicit capture-all | An explicitly configured `strategy=all` follows the current full-fetch/triage behavior. |
| New unstarred message | Header/flags fetched with `BODY.PEEK`; ledger is `skipped`; no document, body fetch, attachment parse, or AI call. |
| Later star | Bounded recheck sees `\Flagged`, atomically moves `skipped -> pending -> indexed`, and produces one ready/failed pipeline document under the existing processing contract. |
| Unstar after capture | Ledger/document remain indexed; no delete, archive, metadata rewrite, or enrichment call. |
| Standard flag only | `\Flagged` matches; keywords, labels, folders, colors, and rule combinations do not participate in v1. |
| Folder move/copy with Message-ID | Destination mailbox discovery attaches a new location by Message-ID; a `\Flagged` state at any present location captures once. |
| Multiple locations with Message-ID | One ledger row/document with multiple location rows; a match at any present location admits. |
| No Message-ID, same UID in two mailboxes | Exact ids differ because the versioned fallback includes canonical base64url mailbox identity; unrelated messages cannot collide. |
| No Message-ID move/copy | Source and destination locations may become separate ledger rows/documents; no heuristic merge is attempted. |
| Fallback canonicalization | ASCII, Unicode, delimiter-containing, and case variants of `INBOX` produce deterministic, delimiter-safe ids under the documented rules. |
| Poll crash before body | Pending intent survives and retries. |
| Crash after document creation | Unique document identity returns the existing id; ledger completes without a second enrichment. |
| Body/item failure | Pending row records sanitized error/backoff; later items still progress. |
| Auth/transport failure | Auth disables immediately; transport increments current stream failure state; no credential leaks. |
| Budget exhaustion | Cursor/recheck progress resumes next poll and oldest skipped rows eventually receive a turn. |
| UIDVALIDITY change | Metadata-only resync rebuilds current locations under budget without bulk body download. |
| Starred to all | Explicit confirmation promotes skipped backlog gradually under capture budget. |
| Secret safety | API/UI/log assertions contain no password, ciphertext, raw body, or secret id. |

## Acceptance criteria

- Existing email streams without `email_capture` use the Starred / Flagged
  default; only explicit `strategy=all` retains capture-all behavior.
- A stream defaults to Starred / Flagged and can explicitly opt into Capture all
  through validated API and accessible web UI; v1 uses only standard IMAP
  `\Flagged`.
- Hermione records an unselected message as recheckable without downloading its
  body or invoking the pipeline.
- `\Flagged` added after the first poll is detected eventually under a
  documented, fair metadata budget and triggers exactly one durable document
  ingest.
- Folder moves/copies and multiple mailbox locations do not create duplicate
  ledger rows or documents when Message-ID is present; without Message-ID,
  mailbox-safe separation prevents collisions but cannot deduplicate the move.
- Pending intent and document identity survive process failure at every boundary;
  item failures retry without blocking unrelated mail.
- Removing `\Flagged` never removes or reprocesses an indexed document.
- `source_version` and `content_hash` retain their mutable-content meanings and
  are not used for flag changes.
- Setup and Settings expose the configured policy, safe status/backlog, clear
  errors, and no stored credential.
- Focused backend/web tests, deterministic integration fixtures, `task e2e`,
  `task check`, migration verification, and `git diff --check` pass.

## Rollout and rollback

1. Ship the additive migration and parser first. With no config changes, every
   stream uses the Starred / Flagged default; capture-all remains explicit.
2. Ship the selective poller behind `strategy=starred`; exercise it with the
   deterministic fixtures before exposing the web selector. Keep `all` behind
   explicit opt-in.
3. Ship API/web setup and status. Existing streams without `email_capture` use
   the Starred / Flagged default; only explicit `strategy=all` remains
   capture-all.
4. During rollout, compare structured counts: skipped rows should correspond to
   metadata fetches, and body fetches should equal pending capture attempts, not
   all discovered mail.
5. Before rolling code back, disable email streams that use `starred` or omit
   `email_capture` and therefore implicitly default to Starred / Flagged, unless
   the user explicitly accepts capture-all behavior. Old code ignores
   `email_capture` and would otherwise resume full ingestion, violating the
   privacy requirement. Preserve ledger/location rows so forward recovery
   remains possible. A database downgrade that removes enum-backed
   `skipped`/`pending` data is a deliberate data-loss operation and must not be
   automated.

## Non-goals

- Gmail API labels, Microsoft Graph categories, OAuth, provider-specific push,
  or IMAP IDLE.
- Writing mailbox state: Hermione will not star, label, move, mark read, delete,
  or archive remote mail.
- Keywords, labels, folder-as-signal rules, color UI, Boolean rule trees,
  negative rules, sender/content rules, rule combinations, or a user-authored
  raw IMAP SEARCH expression.
- Reprocessing or deleting an indexed document when its external signal changes.
- Reclassifying existing all-mail `rejected`/`quarantined` rows as selective
  skips.
- Full historical mailbox/body import when enabling selective mode.
- Automated triage labels for signal-captured messages.
- Deduplicating moves/copies or UIDVALIDITY resets for messages without
  Message-ID. This plan fixes cross-mailbox collisions, not the absence of a
  provider-stable cross-location identity.
- New scheduler infrastructure, a provider webhook service, or a separate email
  ingestion queue.

## Rejected alternatives

| Alternative | Reason rejected |
|---|---|
| Treat unflagged mail as `rejected` | `rejected` is terminal and cannot represent the required later `\Flagged` transition. It would also mix user-controlled capture with classifier triage. |
| Reset the UID cursor and rescan full RFC822 every poll | Detects changes but repeatedly downloads private bodies and can re-run expensive work. Metadata-only rechecks are sufficient. |
| Search only for currently flagged messages | Avoids skipped rows but cannot provide an auditable ledger, fair retry, multi-location identity, or robust transition handling across polling gaps and failures. |
| Store one mailbox/UID in `message_ref` | A Message-ID can have several live locations; JSON mutation is fragile under moves/copies and cannot enforce location uniqueness. |
| Keep `UIDVALIDITY:UID` as the fallback | Both components are mailbox-scoped; two unrelated messages in different watched mailboxes can collide. The versioned fallback must include canonical mailbox identity. |
| Heuristically merge missing-Message-ID mail by subject/sender/date | False merges are worse than an occasional duplicate and would weaken the database identity guarantee. |
| Use flag metadata as `source_version`/`content_hash` | Would conflate admission with content mutability and risks re-enriching on every star/unstar change. |
| Require CONDSTORE/QRESYNC | Efficient but not provider-neutral enough for the first version. Bounded flags-only fetches over known skipped UIDs provide eventual detection on ordinary IMAP. |
| Add Gmail/Graph adapters now | Expands auth, provider semantics, and test surface before the provider-neutral ledger contract is proven. |
| Run selected mail through automated rejection triage | Lets a classifier override explicit user intent, defeating the product outcome. |
| Keep full raw bodies for skipped messages | Unnecessary privacy/storage exposure; pending capture can re-fetch from a normalized location. |

## As-built file ownership

| Area | Shipped files |
|---|---|
| Models/migration | `src/hermione/models/knowledge.py`, `migrations/versions/<new>_selective_email_capture.py`, `tests/test_stream_models.py`, migration tests |
| Config/evaluation | `src/hermione/config.py`, a focused email-capture config/evaluator module under `src/hermione/ingest/streams/`, unit tests |
| IMAP adapter | `src/hermione/ingest/streams/imap.py`, `tests/test_imap_acquire.py` |
| Ledger/service | `src/hermione/triage/service.py`, `src/hermione/streams/service.py`, `tests/test_stream_service.py`, `tests/test_mutable_streams.py` or a focused new selective-capture test module |
| Worker regression | `src/hermione/workers/streams.py`, `tests/test_stream_workers.py` |
| API | `src/hermione/api/schemas.py`, `src/hermione/api/routers/streams.py`, `tests/test_api.py` |
| Typed web seam | `web/src/data/types.ts`, `client.ts`, `http/client.ts`, `mock/client.ts`, `hooks.ts`, and their existing tests |
| Web UI | `web/src/components/shell/command-center/connectors.ts`, `ConnectorConfigView.tsx`, `web/src/pages/SettingsPage.tsx`, focused component tests |
| E2E | `scripts/e2e/reset_db.py`, `web/e2e/hermione.spec.ts`, and existing runner fixtures only as needed for the safe UI flow |

## Product decisions and deferred scope

The shipped v1 decision is: Starred / Flagged is the default for new and
existing missing-config email streams; Capture all is explicit opt-in; only the
standard IMAP `\Flagged` flag is supported; a flag overrides automated
admission triage; skipped/pending/indexed are distinct durable states; rechecks
are bounded metadata-only work; and indexed documents are never undone by
later flag changes. Color UI, keywords, labels, folders, and rule combinations
are deferred.

Optional future choices—provider APIs, MODSEQ optimization, richer capture
rules, color presentation, and classifier labels for captured mail—are
explicitly outside SHA-33 v1 and do not block this implementation.

# Snooze / remind later

## Status

**Implemented in `88c4378` (2026-08-20), with acceptance gaps.**
The API/service/worker/UI support scheduling, the Snoozed view, cancellation,
optimistic concurrency, and idempotent due release. Focused service, API, and mock
client tests exist. The UI currently uses `new Date(datetimeLocalValue)`;
explicit DST gap/ambiguity handling required below is still open, as is a
real-stack browser reminder-loop test. Keep this plan open until those gaps and
the acceptance matrix are resolved.

### Original planning baseline

The contract below distinguishes temporary attention scheduling from processing
status, admission decisions, and archive state. Its outstanding acceptance
requirements remain open even though the core scheduling path is implemented.

## User outcome

When an active Inbox item is not actionable now but must not be forgotten, the
user can defer it until an exact chosen time. It immediately leaves Focus, stays
in the corpus and retains its triage labels, and automatically returns at the
top of Focus when due. The user can see scheduled items, change their time, or
cancel the deferral without treating the item as handled.

The primary use case is an admitted item labeled `needs_reply`, but snooze is a
manual attention-management action, not a classifier action: it is available
to every eligible Inbox document regardless of labels.

## Current state and design decision

The working product has three independent concepts that must remain separate:

| Concept | Current representation | Snooze decision |
|---|---|---|
| Processing | `Document.status`: `pending`, `processing`, `ready`, `failed` | Unchanged. A stream document may be snoozed at any processing status; snoozing never queues, cancels, or re-runs processing. |
| Admission / triage | Ledger dispositions include `skipped`, `pending`, `indexed`, `quarantined`, and `rejected`; the Inbox contains indexed documents, while quarantine is ledger-only. | Unchanged. Snooze is unavailable for quarantined/rejected ledger rows because they have no Inbox document, and it never admits, rejects, reclassifies, or changes labels. |
| Handled state | Nullable `documents.archived_at`: null is active; non-null is archived. Archive is permanent until restored and remains queryable. | Unchanged. Snooze is a temporary visibility overlay on an active document, not a third handled/read state. |

The implementation adds two nullable, timezone-aware columns to `documents`:

- `snoozed_until`: the future UTC instant while an active Inbox document is
  hidden.
- `resurfaced_at`: the UTC instant at which the due schedule was released. It
  is used only to put a newly due item ahead of normally newest items.

This is preferable to a separate reminder table in the first slice: there is
one current schedule per document, no recurring reminders, and the existing
Inbox/Archive transitions already own document attention state. A future
recurrence/history feature can introduce an event table without changing the
meaning of these columns.

## Exact semantics

### Eligibility and state transitions

An eligible target is a document attached to an enabled-or-disabled
`StreamMode.inbox` stream with `archived_at IS NULL`. Stream enablement does
not affect a previously admitted item's eligibility; disabling a source must
not prevent the user from clearing an existing reminder. Manual/capture-mode
documents and ledger-only quarantine/reject rows are ineligible.

| Action | Required source state | Atomic result |
|---|---|---|
| Snooze | Eligible active item; no restriction on current schedule | Set `snoozed_until` to the requested future instant and clear `resurfaced_at`. A new call edits/replaces a current schedule. |
| Cancel snooze | Eligible active item with a schedule | Clear `snoozed_until`, set `resurfaced_at` to now, and return it to the top of Focus immediately. |
| Due release | Eligible active item with `snoozed_until <= now` | Clear `snoozed_until`, set `resurfaced_at` to the release clock, and make it visible at the top of Focus. It is idempotent. |
| Archive | Any active Inbox document, including a scheduled one addressed by a direct API/CLI call | Archive wins: set `archived_at` to now and clear both snooze columns. It cannot later resurface. |
| Restore archive | Archived document | Clear only `archived_at`; because archive cleared the schedule, restore returns it to Focus rather than reviving a stale reminder. |

An item with a future `snoozed_until` is absent from `segment=all`, including
label and stream-filtered Focus views, but remains fully searchable and present
in Library. It is present in the new `segment=snoozed` management view. It is
not shown in Archive. A due item is visible only once the due-release operation
has won; after that it is an ordinary active item with a non-null
`resurfaced_at`.

Focus ordering is deterministic: first `resurfaced_at DESC NULLS LAST`, then
`created_at DESC`, then `Document.id DESC`. This makes every newly due item
visible at the top without altering its source-created timestamp. The Snoozed
view is ordered `snoozed_until ASC, Document.id ASC` so the next reminder is
first. Archive keeps its existing `archived_at DESC` ordering.

Bulk archive remains limited to currently visible active items. Its service
eligibility must exclude records with a non-null `snoozed_until`; a caller who
has a direct id can use the one-item archive action, which explicitly cancels
the schedule as described above. There is no bulk snooze in this scope.

### Clock, timezone, and DST contract

Persistence and service comparisons use aware UTC datetimes only. The API
accepts an RFC 3339 datetime with an explicit UTC offset or `Z`; naive values,
invalid datetimes, and instants not strictly later than the service clock are
rejected with a 422 `invalid_snooze_time`. Responses serialize canonical UTC
RFC 3339 values.

The Web UI presents presets and custom wall-clock input in the user's device
IANA timezone (`Intl.DateTimeFormat().resolvedOptions().timeZone`), always
showing the timezone and resolved offset in the confirmation. Add a small,
tested timezone conversion helper (or a focused timezone dependency) rather
than relying on `new Date(datetimeLocalValue)` silently choosing a DST rule:

- a nonexistent local time during a spring-forward gap is rejected in the UI
  and must be changed;
- an ambiguous fall-back local time requires an explicit “first” or “second”
  occurrence choice and displays its offset;
- presets such as “tomorrow morning” resolve in that same local timezone and
  send the resulting absolute instant to the API.

Services receive a `now` argument in focused tests and otherwise acquire one
`datetime.now(UTC)` value per operation. The due-release update and its feed
query use that same value, avoiding boundary disagreements. Do not compare
naive application/server-local timestamps or use browser time for authorization.

### Worker, polling, and notification assumptions

Add an idempotent Procrastinate periodic task every minute, alongside the
existing `scheduler_tick` convention, that calls `release_due_snoozes(now)`.
It performs one conditional update, is safe when more than one worker observes
the tick, and does not enqueue per-document jobs. A `GET /inbox` service call
also performs the same idempotent due-release sweep before selecting its feed;
this is a recovery path when the worker was stopped while an item became due.

There is no push, email, web-push, sound, or OS/desktop notification in this
scope. While the Focus page is open, its inbox query refetches every 60 seconds
and on normal React Query focus/reconnect behavior; an overdue item therefore
appears within roughly one worker/UI minute in a foreground app. Background-tab
timer throttling is acceptable: opening or focusing Hermione refreshes it, and
the API safety sweep prevents a missed worker tick from making it permanently
hidden. The product promise is resurface in Hermione, not interrupt the user
outside it.

## Persistence and backend contract

### Migration and model

Create one Alembic revision from the current head when implementation begins
(do not hard-code the revision id in this plan). It must:

1. Add nullable `DateTime(timezone=True)` `snoozed_until` and `resurfaced_at`
   columns to `documents`; existing rows remain active/unsnoozed without a data
   migration.
2. Add a partial due-sweep index such as
   `ix_documents_snoozed_due` on `snoozed_until` where `snoozed_until IS NOT
   NULL AND archived_at IS NULL`. Retain the existing
   `ix_documents_stream_archived` index.
3. Remove both columns and the new index on downgrade. Do not rewrite raw
   content, ledger rows, search indexes, or existing archive values.

Update `Document` and the Inbox service dataclasses/models to carry the two
fields where relevant. The public Inbox item only exposes `snoozed_until` in
the Snoozed segment; it is null/omitted for Focus and Archive after due release.
`resurfaced_at` is server ordering metadata, not a frontend-editable field.

### Service functions

Keep business rules in `src/hermione/docs/service.py` (state transitions) and
`src/hermione/triage/service.py` (feed projection), with the API only adapting
them. Introduce narrowly named functions along these lines:

- `snooze_inbox_document(document_id, until, expected_until, now)`
- `cancel_inbox_snooze(document_id, expected_until, now)`
- `release_due_snoozes(now)`
- an expanded `get_inbox_feed(segment, ..., now)` that releases due rows then
  applies `all`, `archived`, or `snoozed` visibility/order predicates.

Lock the target document row when validating/mutating. Separate a typed
not-found result from transition failures: a nonexistent `Document` maps to
404 `not_found`, while a present document in the wrong mode/archive state, a
missing schedule, or a failed compare-and-set maps to 409
`invalid_inbox_transition`. The release operation uses a single conditional
`UPDATE ... WHERE snoozed_until <= :now AND archived_at IS NULL`, so retries
and a concurrent cancel/archive are safe. Refactor the one-item archive path
enough to clear snooze fields atomically; keep its existing response shape and
preserve batch archive/unarchive behavior.

Snooze mutations use `snoozed_until` as an optimistic concurrency token. The
create path supplies `expected_snoozed_until: null`; an edit or cancellation
supplies the canonical instant that the caller last read. Under the row lock,
the service must compare that expected value with the current value before
writing. A mismatch does not modify the document and returns a 409
`snooze_changed`. This prevents a stale Undo or an old editor dialog from
clearing/replacing a newer reminder.

### HTTP API

Extend the existing Inbox router and schemas; preserve existing `all` and
`archived` wire behavior.

| Endpoint | Request / response | Rules |
|---|---|---|
| `GET /api/inbox?segment=all|archived|snoozed&stream&label&limit` | Existing response plus nullable `snoozed_until` on Snoozed items. | `snoozed` lists future scheduled eligible documents; label/stream filters still apply. Unknown segments remain 400. |
| `POST /api/inbox/{document_id}/snooze` | `{ "snoozed_until": "2026-…Z", "expected_snoozed_until": null|"2026-…Z" }` → `{ "snoozed_until": "…Z" }` | Create when expected is null, or replace only the expected current schedule. 422 malformed/past/naive time, 404 missing id, 409 ineligible or `snooze_changed`. |
| `DELETE /api/inbox/{document_id}/snooze` | `{ "expected_snoozed_until": "2026-…Z" }` → `{ "unsnoozed": true }` | Cancel only that expected schedule and resurface now; 404 missing id, 409 absent/changed schedule or other invalid state. |

The API does not accept relative durations, a timezone name, client-provided
`resurfaced_at`, or notification preferences. The server sees unambiguous
instants only; it canonicalizes both schedule values to UTC before comparison.

### CLI and documentation

Add an `inbox` Typer group and matching `HermioneAPIClient` methods:

- `hermione inbox list --segment all|archived|snoozed --limit 50` displays id,
  title, labels, and (for Snoozed) canonical scheduled time.
- `hermione inbox snooze <document-id> --until <RFC3339-with-offset>` calls the
  snooze endpoint and prints the normalized UTC result.
- `hermione inbox unsnooze <document-id> --expected-until <RFC3339-with-offset>`
  conditionally cancels the schedule and reports that it is back in Focus. The
  user can copy the canonical value from `inbox list`; a 409 tells them to
  refresh rather than silently canceling a newer reminder.

The CLI intentionally requires an absolute RFC 3339 instant rather than
inventing an implicit terminal timezone or a relative-duration parser. Update
`docs/guides/api.md`, `docs/guides/cli.md`, and `docs/architecture/web-ui.md`
during implementation to describe the temporary overlay and the no-notification
boundary; do not change roadmap status until the acceptance criteria pass.

## Web, mock, and interaction design

Extend `InboxSegment`, `DataClient`, HTTP client, mock client, React Query
keys/hooks, saved-view validation, and the Inbox URL state to recognize
`snoozed`. Existing saved views with `all`/`archived` remain valid. Add typed
single-item `snoozeInboxItem(id, until, expectedUntil)` and
`cancelInboxSnooze(id, expectedUntil)` methods; their successful mutations
invalidate every `['inbox', ...]` query and the selected document query when
necessary.

In Focus, expose **Snooze** beside the current archive action in the selected
item detail/action surface, not as a row-click side effect and not as a
multi-select action. The menu/dialog supplies accessible presets (later today,
tomorrow morning, next week) plus a custom date/time choice. Confirming it
removes the row, clears detail selection to the nearest surviving Focus item,
and announces “Snoozed until …”; its UndoToast captures the exact canonical
`snoozed_until` returned by the API and invokes conditional cancel with that
token for the five-second existing undo window. A failed request leaves the row
and selection unchanged. If an edit succeeds while that toast is open, dismiss
the old toast; if a stale Undo still reaches the server, show “Snooze changed;
refresh to review it,” leave the replacement schedule intact, and refetch.

Add a **Snoozed** segment beside Focus/Archive. Its rows show the exact local
scheduled time and retain labels/explanation. Its detail action offers **Change
snooze** (replace schedule) and **Unsnooze** (cancel and immediately resurface).
It does not offer Archive through the normal visible-list keyboard flow. The
command palette must not expose Snooze until it receives the same explicit
eligibility data; omitting it in this slice is preferable to an action that can
target a hidden/capture document. Keyboard `e`, `x`, range selection, archive
bulk actions, and saved-view behavior otherwise retain their present meanings.

The mock store gains `snoozed_until` and `resurfaced_at` metadata and applies
the same lazy due-release and ordering rules whenever mock Inbox data is read.
Use controllable fake time in tests; never make mock behavior depend on a real
timer firing. This keeps mock and HTTP clients interchangeable at the typed
`DataClient` seam.

## Non-goals

- Recurring reminders, multiple schedules, reminder notes, history/audit
  timelines, escalation, priorities, or arbitrary workflow states.
- Push/email/OS notifications, background service workers, calendar events, or
  guarantees while the application and worker are both offline.
- Snoozing quarantine/rejected ledger rows, bulk snooze, snoozing Library or
  search results, or changing stream admission policy.
- Read/unread state, changing document processing status, hiding items from
  retrieval/Library, or altering `needs_reply` classifier thresholds.
- User-configurable default timezone separate from the device timezone. That
  becomes necessary only when this private single-user local app gains shared
  accounts or server-hosted reminders.

## Acceptance criteria

1. An eligible active Inbox document can be snoozed to a valid future absolute
   instant, immediately leaves Focus and its filtered variants, remains in
   Library/search, and appears once in Snoozed with its labels intact.
2. A due item is released idempotently, clears its schedule, and sorts above
   normal Focus items by `resurfaced_at`; a stopped worker is recovered by the
   next Inbox read.
3. Changing a schedule replaces the old time only when its expected prior value
   still matches; cancel returns the item to Focus at the top immediately only
   for its expected schedule. A stale edit/cancel/Undo returns 409 and cannot
   remove a replacement reminder. Archive during snooze clears the schedule and
   later restore does not revive it.
4. A naive, invalid, nonexistent local, ambiguous-unresolved, or non-future
   time cannot silently create a different reminder. The persisted/API value is
   an aware UTC instant across DST boundaries.
5. No snooze action is possible for capture/manual documents, archived
   documents, or quarantine/rejected ledger rows; triage disposition, labels,
   and document processing status are unchanged by all snooze transitions.
6. Mock, HTTP, UI, and CLI clients implement the same contract; existing
   archive/unarchive, multi-select, saved views, and quarantine regressions
   continue to pass.
7. The app makes no claim to send external notifications. With a running worker
   and foreground Focus page, due items appear within the documented
   minute-scale polling interval; focus/reopen recovers an overdue item.

## Validation matrix

| Layer | Tests / checks |
|---|---|
| Migration/model | Upgrade a representative database, assert nullable defaults and partial index; downgrade in the migration test path. |
| Service | Fixed-clock tests for create/edit/cancel/release, `until == now` and past rejection, eligibility, archive/restore precedence, idempotent duplicate release, conditional stale-edit/cancel/Undo conflicts, distinct not-found results, visibility, and deterministic orders. |
| API | Schema tests for RFC 3339 offset normalization, required expected schedule values, and 422/404/409 error separation; endpoint tests for all three segments, label/stream filters, stale conditional cancellation, and no partial mutation. Keep existing one-id and batch archive tests. |
| Worker | Unit-test the minute periodic task calls the release service once with UTC time; service integration proves duplicate ticks/no worker-read recovery are harmless. |
| CLI | Mocked API-client tests for argument validation, expected-schedule request paths/body, UTC output, stale-conflict rendering, and `snoozed` listing. |
| Mock/client/hooks | Contract tests for mock/HTTP methods, query invalidation, fake-time due release, conditional cancellation, and that pending mutations do not double-submit. |
| UI | Vitest interaction/accessibility tests for presets, custom timezone/DST validation, Focus removal, Snoozed edit/cancel, stale Undo safety, filter/saved-view compatibility, focus reconciliation, and keyboard guards. |
| E2E | Extend the deterministic seeded Inbox flow: snooze a ready `needs_reply` item, assert Focus/Library/Snoozed state, advance deterministic clock or invoke the release path, assert top resurfacing, then edit/cancel/archive precedence. Save one Snoozed and one resurfaced screenshot. |
| Regression | Run focused backend/frontend suites, `npm test` and `npm run build` in `web/`, then `task check` and `task e2e`; inspect saved screenshots and report environment-only limitations separately. |

## Sequenced TDD implementation slices

### Slice 1 — Specify durable state and time rules

1. Write failing service tests with an injected UTC clock for the state table,
   ordering, due boundary, active/archive eligibility, no triage/status
   mutation, not-found handling, and compare-and-set rejection of stale edits
   and cancellations.
2. Add the `Document` fields and migration from the actual Alembic head,
   including the due partial index; test fresh and upgraded rows.
3. Implement locked snooze/cancel/release service functions and refactor archive
   clearing only as required for the precedence contract. Run the focused
   service/migration tests.

### Slice 2 — Project the state through API and worker

1. Add failing API tests for `segment=snoozed`, request validation, normalized
   response timestamps, 404 versus 409 separation, expected-schedule
   compare-and-set behavior, and visibility/filtering.
2. Extend schemas/router/feed projection and make feed reads perform the
   recovery sweep in the same service-owned operation.
3. Add the minutely Procrastinate task/import path using the established
   periodic-task style; test idempotence rather than sleeping. Re-run Inbox,
   triage, and archive regression suites.

### Slice 3 — Complete non-UI clients first

1. Add `DataClient`, HTTP, mock, hook, and TypeScript type contract tests
   before implementations, using fake time for mock release/order behavior.
2. Add CLI API-client methods and failing Typer tests, then the `inbox list`,
   `snooze`, and `unsnooze` commands.
3. Update API/CLI/architecture docs only after these contracts are verified;
   retain roadmap status as deferred until the full feature ships.

### Slice 4 — Build the accessible Inbox flow

1. Add pure timezone/preset conversion tests, including both DST failure modes,
   and choose/implement the focused conversion helper or dependency.
2. Add the Snoozed segment to router/search/saved-view validation and typed
   query hooks, preserving old saved-view storage.
3. Add detail/menu/dialog actions, status announcements, a token-bound Undo
   that is dismissed on edit, local-time display, stale-conflict/focus
   reconciliation, and pending-state protection through focused component
   tests.
4. Confirm command-palette and bulk-selection regression behavior explicitly;
   do not expand their scope opportunistically.

### Slice 5 — Verify the real reminder loop

1. Add deterministic e2e seed data and controllable clock/release seam; do
   not rely on wall-clock waits.
2. Cover Focus → snooze → Snoozed/Library → due release → top Focus, plus edit,
   cancel, archive precedence, and the no-notification UI copy/absence.
3. Run the validation matrix, inspect screenshots, update this plan with
   verification notes, then update the roadmap and move the plan to history
   only after the shipped behavior meets the acceptance criteria.

## Risks and mitigations

| Risk | Mitigation |
|---|---|
| Snooze becomes a second archive/read state with unclear recovery. | Keep it an explicit two-column temporary overlay with documented archive precedence and a visible Snoozed segment. |
| A due row stays hidden after worker downtime. | Use a minute periodic release plus an idempotent Inbox-read recovery sweep. |
| DST silently schedules the wrong instant. | Convert explicit local-zone choices to an offset-bearing instant; reject gaps and require a fold choice. |
| Browser and mock behavior drift from the API. | Put the contract in `DataClient`, use fake clocks, and test the same visibility/order cases at every seam. |
| Resurfaced items are buried behind newer source items. | Persist `resurfaced_at` and make it the first Focus ordering key. |
| Snooze accidentally alters classifier/admission state. | Restrict it to existing Inbox documents and assert ledger/disposition/labels are unchanged in service tests. |

# Calendar integration (ICS-first)

## Status

**Deferred by product decision (2026-08-17).** Retain this plan as the shaped
Milestone 3 option, but do not start implementation until the privacy and
provider-authentication tradeoffs below are explicitly reopened. The immediate
priority remains the shipped RSS/email/developer-stream work and its remaining
cross-source improvements.

The plan extends the existing stream registry, mutable-item ledger,
encrypted-secret store, worker scheduler, and typed API/UI seam; it does not
introduce a separate calendar database or a provider-specific account
integration.

## User outcome

A user can add a read-only calendar subscription and have useful meeting records
appear in Hermione alongside email, RSS, GitHub, and Jira. They can search and
ask about meeting titles, descriptions, people, locations, time ranges, status,
and recurrence, while retaining a linkable document identity as the event is
edited or cancelled upstream. Calendar data defaults to Library/Ask capture;
the user may choose the existing Inbox presentation mode when that is genuinely
useful for their workflow.

## Bounded v1 scope

V1 supports one **read-only HTTPS iCalendar (ICS) subscription URL per
`calendar` stream**, plus lossless `webcal://` input normalization to its HTTPS
equivalent for published iCloud calendars. It is protocol-neutral in the sense
that the domain model and adapter boundary represent an iCalendar source rather
than Google, Apple, Microsoft, or a specific CalDAV server.

- Parse standard `VCALENDAR` / `VEVENT` data using a maintained iCalendar
  parser (`icalendar` is the proposed dependency).
- Materialize one mutable Hermione document per iCalendar `UID` (a recurring
  series and its detached exceptions remain one document). This keeps document
  identity stable and avoids creating an unbounded document for every recurrence
  occurrence.
- Index non-recurring events and recurring-series descriptions that intersect a
  bounded time window: default 30 days of history and 90 days ahead. The
  normalized document describes a recurrence rule; it does not re-enrich merely
  because a generated next occurrence changes as time passes.
- Preserve the event's useful structured fields in `Document.source_meta`, use
  `source_name = "calendar"`, and run admitted records through the existing
  mutable-item pipeline (chunk, embed, summarize, entities, links).
- Use conditional HTTP GET (`ETag` / `Last-Modified`) when supplied, the
  existing per-stream advisory lock and poll queue, existing encrypted secret
  storage, and the existing stream CRUD/poll/reset surfaces.
- Treat calendar events as deterministic, admit-by-default stream items. V1
  does not apply the email classifier or quarantine model.
- Surface setup and operational status in the existing Command Center and
  Settings stream management flow, with a narrow calendar creation contract.

### Explicit non-goals

- CalDAV discovery, credentials, `sync-collection`, `calendar-query`, or any
  write method (`PUT`, `DELETE`, RSVP, invite creation). CalDAV is the next
  protocol only after ICS v1 is proven.
- Google Calendar, Microsoft Graph/Outlook, Apple Calendar, Exchange/EWS, and
  provider OAuth/API integrations.
- Local `.ics` file import, arbitrary `webcal:` transports, HTTP Basic auth,
  client certificates, and URL user-info. The creation boundary accepts a
  `webcal://` published-feed URL only by replacing its scheme with `https://`
  before validation/fetching; it never falls back to HTTP. One-off file
  ingestion is outside this stream plan.
- A dedicated calendar/timeline view, date-grid, reminders, notifications,
  availability/free-busy calculations, conflict detection, travel time, or
  task extraction.
- Per-occurrence documents, attendee relationship entities, automatic meeting
  notes/transcript capture, attachment fetching, conference-link actions, and
  auto-linking an event to emails beyond the existing entity/same-topic and
  future cross-source relationship work.
- Interpreting an event absent from a later ICS snapshot as deleted. Only an
  explicit `STATUS:CANCELLED` changes an existing document to cancelled in v1.
- Retrospective backfill of all historical events or calendar triage rules.

## Protocol and provider assumptions

### ICS comes first; CalDAV follows later

ICS is the right first protocol because it is a broadly exported, read-only
format with no provider account model, no OAuth callback, and a natural fit for
the existing HTTP polling architecture. V1 fetches only `https://` URLs after
validation. At the input boundary, it accepts the standard `webcal://` spelling
only by canonicalizing it to the same `https://` URL before storage, hashing,
or network I/O; this covers iCloud's published-calendar links without allowing
an insecure transport fallback.

The implementation must define a small adapter contract now, for example:

```python
class CalendarSourceAdapter(Protocol):
    async def fetch(self, stream: Stream, cursor: dict | None) -> CalendarFetchResult: ...

# CalendarFetchResult: not_modified, events_by_uid, next_cursor, diagnostics
```

The ICS adapter implements the contract with conditional GET. A future CalDAV
adapter can implement the same output with a server sync token, while retaining
the `UID`-based document/ledger semantics. Do not add a dormant CalDAV client or
dependency in the ICS change.

### iCalendar interpretation rules

- A missing, blank, control-character-containing, or overlong `UID` is not
  safely materialized. Skip it with a redacted diagnostic and continue; never
  manufacture identity from title/date text.
- Canonical external identity is
  `ical:v1:<base64url(UTF-8 NFC UID), no padding>`. All `VEVENT` components
  sharing the UID are combined deterministically, including `RECURRENCE-ID`
  exceptions. The `stream_id` already scopes this identity.
- A series is included when its master or an exception intersects the configured
  window. A non-recurring event is included when `[DTSTART, DTEND)` intersects
  it. Date-only events use an exclusive end date per RFC 5545; events without a
  usable start are skipped rather than guessed.
- Preserve `TZID`, floating-time status, and all-day status. Store normalized
  absolute timestamps where conversion is unambiguous and the original iCalendar
  values/time-zone identifiers for round-trip interpretation. Do not silently
  apply the host machine's zone to a floating time.
- Group component order must not change the resulting content hash. Folded
  document content contains the current event status, title, temporal details,
  recurrence rule, organizer/attendees, location, and description; cancelled
  events begin with an unmistakable cancellation status.
- V1 does not expand recurrence into time-moving prose. It may calculate a
  `next_occurrence_at` for metadata/display, but that volatile projection must
  not be part of `content_hash` or normalized content.

## Data model and metadata

No new calendar-specific document table is needed. Calendar uses the proven
mutable ledger and stable document identity.

| Existing store | V1 use |
|---|---|
| `streams` | `kind = calendar`; `mode` defaults to existing `capture`; opaque stream locator, non-secret protocol/config, encrypted subscription URL, cursor, poll health. |
| `encrypted_secrets` | Holds the complete ICS subscription URL because signed/private feed URLs are bearer secrets. The URL must not be stored in `streams.url`, `config`, logs, API responses, or browser-local state. |
| `stream_triage_ledger` | One `indexed` row per `(stream_id, ical external_id)`; reuses `source_version`, `content_hash`, `document_id`, and `last_ingested_at`. Calendar does not add `skipped`/`pending` semantics. |
| `documents` | One replace-in-place document per calendar UID, tagged with `stream_id`, `external_id`, and source `calendar`. Existing unique partial index remains the final idempotency guard. |
| `sources` | Requires an idempotent `calendar` seed; current seed migration includes only `url`, `file`, `note`, `rss`, and `email`. |

`streams.url` must be an opaque non-secret locator such as
`calendar:ics:<sha256(canonical_subscription_url)>`, not the remote URL. It
supports the existing uniqueness constraint and safe generic stream rendering.
The actual URL is encrypted in the row referenced by `secret_id`. A dedicated
rotation endpoint replaces this secret in-place, updates the opaque digest, and
clears the conditional cursor without changing `stream_id`, ledger rows, or
documents.

Strict Pydantic/domain configuration stored in `streams.config` is limited to
non-secret values:

```json
{
  "protocol": "ics",
  "lookback_days": 30,
  "lookahead_days": 90,
  "max_events_per_poll": 5000
}
```

Unknown fields, values that are neither HTTPS nor normalizable `webcal`, control
characters, out-of-range windows, and event limits above the hard cap are
rejected. Operational defaults and hard caps belong in `Settings`, not the basic
UI. Proposed settings are
`calendar_ics_max_bytes` (10 MiB default, 50 MiB cap),
`calendar_ics_max_events_per_poll` (5,000 default, 20,000 cap),
`calendar_lookback_days` (30), and `calendar_lookahead_days` (90).

`Document.source_meta["calendar"]` uses a versioned, JSON-safe shape like:

```json
{
  "schema_version": 1,
  "protocol": "ics",
  "uid": "provider UID",
  "status": "confirmed",
  "sequence": 4,
  "dtstamp": "2026-08-16T18:30:00Z",
  "last_modified": "2026-08-16T18:30:00Z",
  "starts_at": "2026-08-20T16:00:00Z",
  "ends_at": "2026-08-20T16:30:00Z",
  "time_zone": "America/Los_Angeles",
  "is_all_day": false,
  "recurrence_rule": "FREQ=WEEKLY;BYDAY=WE",
  "exceptions": [{"recurrence_id": "2026-08-27T16:00:00Z", "status": "cancelled"}],
  "organizer": {"name": "Ada", "email": "ada@example.com"},
  "attendees": [{"name": "Lin", "email": "lin@example.com", "partstat": "ACCEPTED", "role": "REQ-PARTICIPANT"}],
  "location": "Room 4A",
  "next_occurrence_at": "2026-08-20T16:00:00Z"
}
```

Do not put the subscription URL, calendar feed name supplied by the server,
credentials, or conference join URL in metadata. Event descriptions remain
ordinary local corpus content, so users should understand that included join
links and private notes are searchable locally.

## Sync, cursor, and idempotency semantics

### Cursor

For `protocol = ics`, `streams.cursor` contains only conditional-fetch state:

```json
{"protocol": "ics", "etag": "...", "last_modified": "..."}
```

On a successful `304 Not Modified`, update `last_polled_at`/success health but
leave the cursor intact. On a valid `200`, parse and process its bounded event
set first; persist returned validators only after every eligible item has been
handled successfully. A network error, redirect validation failure, parser-wide
failure, size-limit failure, or item materialization failure leaves the old
cursor in place so the next poll safely retries the snapshot. Transient failures
use `record_stream_failure`; malformed UID-less components are isolated item
diagnostics, not a reason to block all other valid events forever.

If a server does not send validators, Hermione may poll the full bounded feed
again; ledger version/hash gates make this correct, though less efficient.
`reset-cursor` clears only these validators and intentionally does not delete
documents or ledger identity.

### Mutable event rules

For each canonical UID group, construct a deterministic materialization and:

1. Compute `source_version` from meaningful provider revision markers in
   canonical order (`SEQUENCE`, `DTSTAMP`, `LAST-MODIFIED`, plus a canonical
   component revision fingerprint). It is a cheap change hint, never the sole
   correctness guarantee.
2. Compute `content_hash` from stable, indexable material: title, description,
   status, start/end/all-day/time-zone data, recurrence rule/exceptions,
   organizer, attendees, and location. Exclude the poll time, cursor, and
   `next_occurrence_at` projection.
3. For a new UID, call `upsert_stream_item(..., "calendar", ...)`, then write
   an `indexed` ledger row only after a ready document exists.
4. For an unchanged version and hash, do no pipeline work. For changed version
   but identical hash, update only `source_meta` and the ledger's
   `source_version`; do not re-embed or call the LLM.
5. For a changed hash (including time, description, attendee, recurrence, or
   explicit cancellation changes), call `upsert_stream_item` so the existing
   document id is reprocessed in place, then update the ledger.

The poll holds the existing per-stream advisory lock. The ledger unique key and
the document partial unique key make a retry or duplicate Procrastinate job
safe. If a process crashes after document creation but before its ledger write,
the next poll finds the tagged document and repairs/reprocesses it; it must not
create a second document. This is at-least-once polling with idempotent
materialization, not exactly-once remote delivery.

`STATUS:CANCELLED` is a normal content-bearing update: retain the document and
its id, update it to show cancelled state, and keep it searchable as historical
context. Absence from a feed is never a cancellation signal in v1, because
providers may use bounded snapshots, retention policies, or incomplete exports.

## Processing pipeline

```mermaid
flowchart LR
    A[Scheduler / force poll] --> B[Load calendar stream and decrypt ICS URL]
    B --> C[Validate HTTPS and public redirect targets; conditional GET]
    C -->|304| D[Record successful poll]
    C -->|200| E[Bounded iCalendar parse and group VEVENTs by UID]
    E --> F[Canonical event materialization + version/hash]
    F --> G{Ledger/hash gate}
    G -->|new or content change| H[upsert_stream_item]
    G -->|metadata only| I[Update source_meta + ledger]
    G -->|unchanged| J[No enrichment]
    H --> K[Existing normalize → chunk → embed → summary → entities → links]
    I --> L[Commit validators only after all items succeed]
    J --> L
    K --> L
```

The calendar adapter returns constructed Markdown (`text/markdown`) plus
event-group iCalendar bytes as raw provenance. It does not route the data through
Docling. Existing stream ingestion then supplies all shared processing,
relationship extraction, query filtering, Library rendering, and source icons.
Calendar documents use the normal `pending → processing → ready | failed`
status. A failed materialization is retryable under the unchanged cursor rather
than being silently marked indexed.

## API, CLI, MCP, and UI surfaces

### HTTP API

- `POST /api/streams/calendar` accepts a strict
  `CalendarIcsStreamCreateRequest`: `calendar_url`, optional display `title`,
  optional existing stream `mode`, and bounded non-secret window settings. It
  encrypts `calendar_url`, creates the opaque stream locator, and never returns
  the supplied URL.
- `PATCH /api/streams/{id}/calendar-source` accepts only a replacement
  `calendar_url`, rotates the encrypted secret, updates the opaque locator, and
  clears conditional validators. It is restricted to `kind = calendar`.
- Existing `GET /api/streams`, generic enable/mode/interval update,
  `POST /poll`, `POST /reset-cursor`, and delete remain the management API.
  `StreamModel` exposes safe config and health, never a subscription URL or
  secret identifier. A calendar-specific safe status field may expose protocol,
  latest event count, and sync time only if it can be derived without secrets.
- The generic `POST /api/streams` continues to support RSS only; calendar must
  use the narrow endpoint so secret-bearing URLs cannot enter a generic config
  blob or response.

### CLI and MCP

- Add a `hermione calendar` group: `add --url-file PATH [--title ...]`, `list`,
  `poll [STREAM_ID]`, `reset-cursor STREAM_ID`, `rotate-url --url-file PATH
  STREAM_ID`, and `remove STREAM_ID`. `--url-file` avoids placing private feed
  URLs in shell history; require a regular, owner-readable file and clear the
  process value promptly. A plain `--url` is deliberately not part of v1.
- Existing CLI search/list/document commands and MCP `search`, `answer`, and
  retrieval tools work with `source_type="calendar"` once the source is seeded.
- Do not add MCP calendar-setup or URL-rotation tools in v1: signed subscription
  URLs may be persisted in an AI-client transcript or tool log. Revisit only
  with an explicit secret-entry UX.

### Web UI

- Add `calendar` to `ConnectorKind`, the connector registry, data-client
  request/types/hooks, mock fixtures, and HTTP client. Add a `CalendarConfig`
  form to the existing connector view with a password-style subscription-URL
  input, optional label, explanatory read-only/privacy copy, client validation,
  error focus, and immediate field clearing after submission.
- Add the Calendar card to Command Center's Data Streams. Settings continues to
  show the generic stream health and enable/mode/poll controls using the safe
  stream response. A stream's opaque locator must never be rendered as a useful
  URL; use the user label or a neutral "Private calendar" fallback.
- Do not add a calendar grid or timeline. Calendar results appear in existing
  Library filters, source badges, document detail, and Ask/Search just like
  current stream items.

## Security and secret handling

- Require `HERMIONE_ENCRYPTION_KEY` before calendar creation or URL rotation;
  create/rotate must fail closed if it is unavailable. Reuse `secret_id` and
  Fernet helpers, replacing and deleting the old encrypted secret transactionally
  only after the replacement is durable.
- Treat the complete ICS URL as sensitive even when it has no query parameter:
  tokenized paths are common. Never persist it plaintext outside temporary
  request/process memory; do not log it, hash it only for opaque identity, and
  redact query/path in diagnostics. Do not include it in API models, browser
  storage, test snapshots, fixtures, or exception strings.
- Canonicalize `webcal://` to `https://` before all checks. Then permit HTTPS
  only, reject embedded user credentials and fragments, cap redirect count, and
  validate the initial URL and every redirect destination against the RSS
  public-address SSRF policy before connecting. Preserve the E2E-only loopback
  escape hatch only in the isolated test environment.
- Use read-only GET with a bounded timeout, response-size limit before parsing,
  event-count limit, and no automatic authorization headers/cookies. Do not
  follow a redirect to a different unsafe scheme or private/link-local address.
- Calendar descriptions, attendee identities, locations, and organizer details
  are intentionally personal corpus data. They are stored locally and searchable
  but never sent to a calendar provider beyond the source GET. Existing model
  providers may receive normalized content during enrichment; this follows
  Hermione's configured local-first/OpenRouter policy and must be stated in the
  setup copy.

## Dependencies and migration strategy

- Add one direct runtime dependency on a maintained RFC 5545 parser,
  proposed `icalendar>=6`. Do not add a CalDAV library, recurrence-expansion
  library, or provider SDK in this change.
- Reuse `httpx`, `procrastinate`, SQLAlchemy/psycopg, the encrypted secret
  helpers, stream poll advisory lock, mutable reprocess path, and existing
  source/icon/filter registries.
- The implementation migration is one additive Alembic revision, generated at
  implementation time after confirming `alembic heads`. At plan time the sole
  head is `c4d5e6f7a8b9`; if it remains the sole head, set it as
  `down_revision`. If another approved migration lands first, rebase onto the
  then-current sole head; if multiple heads exist, coordinate a merge revision
  rather than silently choosing a branch.
- The migration id is generated by Alembic (do not pre-reserve a pseudo-random
  id in this plan) and named `calendar_ics_stream_v1`. It must idempotently seed
  `sources.name = 'calendar'`. `StreamKind.calendar`, the `streams` secret link,
  document stream identity, and mutable ledger columns already exist, so this
  plan should not alter those enums/tables unless implementation proves a new
  invariant cannot be represented.
- Add schema/model migration coverage proving upgrade from the current head and
  downgrade behavior for the source seed. Do not modify old migrations.

## Acceptance criteria

- A user can create a labeled, read-only ICS stream through the API, CLI
  URL-file path, and Command Center; the URL is encrypted and never returned by
  stream-list/status responses.
- A valid ICS fixture with timed, all-day, recurring, detached-exception, and
  cancelled events creates calendar-source documents with stable UID identities
  and the documented metadata shape.
- The first poll ingests only events/series intersecting the approved bounded
  window. Re-polling an unchanged fixture does not create documents or invoke
  enrichment again.
- An upstream description/time/attendee/recurrence/cancellation change keeps
  the document id stable and reprocesses exactly once. A revision-marker-only
  metadata change updates source metadata without re-enrichment.
- `304` records a successful poll with no parser/ingest work. A failed fetch or
  materialization does not advance validators; retry is safe and does not make a
  duplicate document.
- An explicit cancellation remains a searchable, clearly cancelled document;
  an event merely absent from a later snapshot remains untouched.
- Worker dispatch recognizes `StreamKind.calendar`; scheduled and manual polls
  use the same handler, lock, health/backoff, safe error handling, and disabled
  stream behavior as existing streams.
- Calendar is selectable/filterable in Library and usable by existing Ask/Search
  retrieval; the UI never displays the private source URL.
- `task check`, focused backend/UI tests, and the real-stack calendar E2E pass
  without network access to a live provider or an external model.

## Validation matrix

| Layer | Deterministic evidence |
|---|---|
| Migration/model | Upgrade from current Alembic head seeds `calendar` exactly once; ORM enum/source lookup and opaque locator/secret relationship work; no unrelated schema drift. |
| ICS adapter/parser | Fixture tests for `webcal → https` normalization, conditional headers/304, unsafe scheme and redirect rejection, response/event limits, escaped text, UTC/TZID/floating/all-day values, duplicate component ordering, UID validation, recurring master plus exception grouping, explicit cancellation, and bounded-window inclusion. |
| Sync and idempotency | Stateful fake HTTP transport proves first 200, unchanged 304, validator-less repeat, source-version/hash gates, metadata-only update, content-bearing replace-in-place, crash/retry repair, cursor non-advance on failure, and no deletion on omitted events. |
| Services/workers | Service tests prove encrypted URL resolution/redaction, lock behavior, failure threshold/disable behavior, calendar dispatch in `poll_stream`, stream create/rotate/delete secret lifecycle, and existing RSS/email/GitHub/Jira dispatch regressions. |
| API/CLI/MCP | API contract tests prove invalid requests and secret-free responses; CLI tests prove URL-file validation/output redaction and management commands; regression tests prove existing MCP retrieval finds calendar documents but no secret-entry tool exists. |
| Web unit | Type/data-client/mock tests cover calendar create and safe stream serialization; component tests cover validation, error focus, field clearing, accessible labels, and no source URL in Connector/Settings rendering. |
| Real-stack E2E | Disposable Postgres + local ICS fixture server + fake processing boundary + API/worker/Vite/Playwright: create stream, force/scheduled poll, see ready Calendar item in Library/Ask filter, modify/cancel fixture and retain document id, confirm safe Settings status, and verify private URL is absent from DOM/API payloads. |
| Full regression | `task format` (if needed), `task check`, targeted `pytest` calendar suites, web `npm test`, and the repository E2E command. External ICS, CalDAV, and live model tests are intentionally excluded. |

## Sequenced implementation tasks

1. **Confirm decisions and establish contracts.** Resolve the approval items
   below; add the `icalendar` dependency; define strict calendar config/request
   models, safe stream serialization, adapter/result types, event canonicalizer,
   and fixtures before touching worker dispatch.
2. **Schema and source foundation.** Generate the single additive migration from
   the verified head; seed `calendar`; add model/service support for opaque
   calendar locators, encrypted URL creation/rotation, and transactional secret
   replacement. Add migration and secret-redaction tests.
3. **ICS acquisition and canonical materialization.** Implement `webcal → https`
   canonicalization, HTTPS/SSRF/redirect/size safeguards, conditional GET,
   iCalendar parsing/grouping,
   bounded-window selection, deterministic Markdown/raw provenance/metadata,
   UID identity, source version, and content hash. Build comprehensive adapter
   fixture tests before polling integration.
4. **Mutable poll integration.** Implement calendar polling with the existing
   lock, ledger gates, metadata-only update path, `upsert_stream_item`, explicit
   cancellation behavior, health/backoff, and cursor-commit rules. Add worker
   dispatch and retry/idempotency tests; confirm existing stream tests remain
   green.
5. **Management surfaces.** Add narrow API create/rotate contracts and API-client
   methods; add the CLI calendar group with URL-file input; wire Calendar into
   the web data seam, connector setup, and safe Settings labeling. Do not add
   MCP setup mutation or calendar-grid UI.
6. **End-to-end verification and documentation closure.** Add local ICS fixture
   support to deterministic real-stack E2E, execute the validation matrix,
   document operator/setup behavior in the relevant guide, record any approved
   deviations in this plan, then update the roadmap only when all acceptance
   criteria are shipped and verified. Move this plan to `docs/history/` only at
   that point.

## Decisions requiring product approval

1. **Protocol scope:** approve the recommended ICS-only, read-only v1, with
   HTTPS transport plus lossless `webcal → https` normalization for published
   iCloud feeds. CalDAV remains the next protocol rather than shipping both
   simultaneously.
2. **Privacy/storage:** approve encrypting the entire subscription URL and
   exposing only an opaque digest, which requires a configured encryption key
   and rules out generic stream creation/MCP setup for calendar URLs. Also
   approve iCloud's published-link prerequisite: its "Public Calendar" link is
   bearer-accessible to anyone who obtains it, even though Hermione stores it
   locally as a secret; private iCloud sharing needs later CalDAV support.
3. **History and horizon:** approve the recommended 30-day lookback, 90-day
   lookahead, 5,000-event default cap, and one-document-per-UID/series model
   instead of all-history or per-occurrence records.
4. **Cancelled/removed semantics:** approve retaining explicit cancellations as
   searchable historical documents and never inferring deletion from a missing
   snapshot event in v1.
5. **Presentation and sensitive fields:** approve `capture` as the default
   stream mode and local storage/search of organizer, attendee email/name,
   location, and description data; a calendar grid, reminder flow, or redacted
   attendee policy would be a separate product scope.

## Deferred-provider assessment

The following evidence informed the deferral. It describes what a future
calendar phase must decide; it does not expand v1 scope.

| Option | Advantages | Costs and constraints |
|---|---|---|
| Published ICS | Smallest adapter: read-only HTTPS fetch, simple validators, no OAuth callback, and one secret URL. Google offers a Secret iCal address for read-only subscription when Workspace policy permits it. | A link is bearer access. iCloud's user-facing share flow requires enabling **Public Calendar**, so anyone with the link can subscribe; a local encrypted copy does not make the upstream calendar private. Workspace admins can hide or disable the Secret iCal/export capability. ICS is snapshot polling rather than authenticated calendar sync. |
| Authenticated iCloud CalDAV | Keeps personal calendars private; supports account discovery and standards-based sync tokens, avoiding a public link. Apple Account access can use a separate, revocable app-specific password rather than the primary password. | Requires two-factor authentication and encrypted credential lifecycle/rotation. The credentials can access the calendars available to the Apple Account, so a selected-calendar UI limits ingestion but not credential authority. A main Apple Account password reset revokes app-specific passwords, requiring repair. |
| Authenticated Google Workspace CalDAV | Uses the CalDAV protocol and can reach private work calendars without publishing an ICS link. The shared event-materialization and sync engine could be reused after authentication. | It is **not** iCloud-style username/app-password setup: Google requires HTTPS OAuth 2.0, a registered Google Cloud client, browser consent, encrypted refresh-token storage, and current endpoint/quota handling. Basic auth is refused; Workspace admin consent, API policy, or third-party-app controls may block the flow. |

### Consequence

There is no safe, uniform "CalDAV credentials" form for both providers. The
transport and event model can be provider-neutral, but authentication must have
separate adapters: iCloud app-specific-password handling and Google OAuth 2.0
handling. That adds secret UX, refresh/revocation recovery, consent/error
states, and provider-specific validation beyond the deliberately small ICS
proposal.

The feature is therefore deferred rather than asking the user to expose an
iCloud personal calendar through a public link or rushing a multi-provider auth
surface. Reopen it when private-calendar coverage is a higher priority and the
product approves either (a) a scoped iCloud CalDAV connector first, or (b) a
full provider-authentication phase including Google Workspace OAuth.

Evidence: Apple documents that public iCloud calendar sharing distributes a
calendar URL and that third-party calendar access can use revocable
app-specific passwords; Google documents that its CalDAV server requires HTTPS
OAuth 2.0 and rejects Basic authentication. [Apple public calendar sharing](https://support.apple.com/en-ie/guide/iphone/iph7613c4fb/ios),
[Apple app-specific passwords](https://support.apple.com/en-au/102654), and
[Google CalDAV authentication](https://developers.google.com/workspace/calendar/caldav/v2/guide).

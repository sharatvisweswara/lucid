# Slack integration (gated, 15-minute summary snapshots)

## Status

**Implemented in `0f40b72` (2026-08-20), with release verification pending.**
OAuth setup, selected-channel activation, bounded summary snapshots, and focused
adapter/API/UI tests are present; channel validation was tightened in `d010e55`.
The original lower-noise triage/capacity gate has no recorded real-use evidence,
and a real test-workspace run remains necessary. Use
`docs/guides/slack-verification.md` for setup verification and the acceptance
criteria below for connector behavior. Merging the code does not satisfy the
release gate. The original design and prerequisites below remain the basis of
that review.

### Original planning baseline

Slack remains subject to the lower-noise triage and capacity release gate.
Bounded channel/thread summaries preserve the existing enrichment pipeline and
avoid treating Hermione as a full Slack archive. The implementation review
uses `docs/architecture/personal-streams.md`, `docs/plans/stream-triage.md`, and
`docs/plans/dev-streams.md` as related design context.

## User outcome

After the gate is met, a user can connect one Slack workspace read-only, choose
a small set of channels, and retain only meaningful conversations in Hermione.
Every 15 minutes, Hermione reads recent activity in explicitly selected channels
and stores only a bounded current summary of each qualifying conversation or
thread—never individual Slack messages or a raw transcript. A reply, edit, or
deletion refreshes or removes that summary without producing duplicate
documents. The user can inspect why a summary was admitted or quarantined, and
can always keep Slack data out of Hermione by disabling or removing the stream.

Slack is a knowledge signal, not a replacement Slack client: Hermione never
posts, reacts, marks messages read, changes channel membership, sends DMs, or
attempts to mirror a workspace.

## Release gate and prerequisites

Do not treat the connector as release-verified until a product owner records that all
of the following are true. The evidence should come from ordinary lower-noise
streams, principally selective IMAP and any subsequently approved low-volume
mutable stream—not from a synthetic Slack corpus.

1. **Triage reliability is demonstrated.** The current deterministic gate,
   quarantine/review path, and inbox presentation work in daily use for a
   representative period. Review data must show that uncertain items are being
   quarantined rather than silently lost, and that admitted items are useful
   enough to justify their enrichment cost. Set the review period and acceptable
   quarantine/admit correction rates when reopening; do not invent success
   numbers retroactively.
2. **The review loop is operational.** A user can inspect a quarantined item's
   meaningful preview, admit it without loss, reject it, and understand the
   matched rule/labels. The current admit implementation is IMAP-specific, so a
   reusable **summary-payload** admission contract must exist before Slack can
   quarantine items; Slack must not fall back to provider re-fetch or raw-message
   retention.
3. **Capacity is measured.** Poll and ingest health show bounded backlog and no
   recurring starvation of ordinary email/RSS work. The local model's
   single-enrichment constraint is respected under the existing poll/ingest queue
   topology.
4. **Secret and local-admin boundary are accepted.** Slack OAuth client
   configuration and tokens are managed only by the local backend administrator.
   The split-backend/remote-client boundary must continue to reject credentialed
   setup and never serialize secrets to the web client, MCP transcript, or CLI
   output.
5. **A real test workspace is available.** It contains selected public channels,
   a private channel the user may access, an edited message, a deleted message,
   threaded replies, bot messages, and a rate-limit test double. No production
   workspace should be used as the sole regression fixture.

If any condition regresses during a limited rollout, disable the Slack stream
and return to the lower-noise triage work; do not loosen default admission to
make the connector look productive.

## Smallest useful v1

V1 is **one read-only workspace per stream, with an explicit allow-list of
channels and 15-minute, summary-only thread snapshots**.

- A stream captures only configured `channel_id`s. Channel discovery may help
  populate that allow-list, but discovery never implies capture. New channels,
  DMs, group DMs, Slack Connect channels, canvases, huddles, clips, files, and
  search results are out of scope.
- The persisted document unit is a concise current summary of a root message
  and its current replies. An unthreaded message is a one-message conversation.
  Slack messages are fetched only transiently to make the summary and are never
  persisted as individual documents, document raw content, quarantine payloads,
  logs, or API/UI responses. Replies never become separate documents.
- Default capture is **participation or direct-mention threads only** in selected
  channels: the installing user authored a message/reply, is mentioned, or
  explicitly adds the root timestamp to a per-stream include list. The UI must
  say that broad channel archival is not enabled in v1. This is intentionally
  stricter than an all-channel archive.
- A qualifying thread is subject to deterministic triage and then a bounded
  summary/classifier-policy step. Only the resulting structured conversation
  summary enters the normal mutable upsert path; ambiguous summaries quarantine;
  only high-precision deterministic exclusions hard-reject.
- The default initial backfill is the most recent **7 days, capped at 100 root
  conversations per selected channel**, processed oldest first. Both values are
  visible and may only be reduced in v1. There is no historical workspace import.
- A Slack stream has a fixed minimum `poll_interval_seconds` of **900**. The
  scheduler still ticks each minute, but dispatches a Slack snapshot only when
  it is due. The UI may allow a slower cadence but never a faster one in v1.
- The stream defaults to existing `capture` mode, so summary documents enrich
  and appear in Library/Ask without automatically filling the Inbox. A user can
  explicitly choose `inbox` mode for a very small, proven-useful configuration.

This is useful for remembering conversations the user was involved in, while
avoiding the false promise that Hermione has complete Slack history.

### Explicit non-goals

- Full-workspace or all-message archival, channel-wide capture by default, DMs,
  multi-party DMs, Slack Connect/external organizations, Enterprise Grid org
  aggregation, shared-channel data, and multiple workspaces in one stream.
- Writing to Slack of any kind: posting, reactions, read markers, reminders,
  slash commands, message actions, unfurls, membership changes, or token
  impersonation beyond the read scopes required by the installing user.
- Event push, Socket Mode, a public webhook endpoint, real-time guarantees, or
  a persistent socket worker. V1 is bounded polling; revisit push only after a
  packaged/supervised local worker exists.
- Files/attachments, file OCR/download, images, audio/video, canvases, huddles,
  clips, rich link expansion, reactions as content, emoji-only messages, or
  preserving every Block Kit rendering detail.
- A Slack browser, channel viewer, chat UI, unread/read state, notifications,
  task extraction, automatic replies, raw-message archive, or per-message graph
  UX.
- Workspace-wide user/profile synchronization, email-address collection,
  organization directory storage, or persisted user identity resolution beyond
  the IDs needed for temporary participation checks.
- Historical versioning, edit audit history, legal hold/eDiscovery, or an
  assertion that a deleted remote message was purged immediately.

## Provider, authentication, and API assumptions

### Provider model

V1 targets Slack's HTTP Web API through a locally owned, internal custom Slack
app. It does not support a commercial distributed integration or Marketplace
installation. That distinction is material: Slack documents special
`conversations.history` and `conversations.replies` limits for newly installed
non-Marketplace distributed apps, while internal customer-built apps are not in
that reduced category. Reconfirm the app classification and current rate limits
at implementation time against Slack's [rate-limit documentation](https://docs.slack.dev/apis/web-api/rate-limits/)
and [2025 policy clarification](https://docs.slack.dev/changelog/2025/05/29/rate-limit-changes-for-non-marketplace-apps/).

Use OAuth v2 for a **user token**, not a bot token supplied by copy/paste. A
user token represents the installing user's existing visibility; this is the
least surprising model for a private, single-user knowledge engine. The app
must not use a token to bypass private-channel access or organization policy.
Slack's [token model](https://docs.slack.dev/authentication/tokens/) describes
this user-visible-access behavior.

The narrow initial scope set is:

| Need | User scope | V1 use |
|---|---|---|
| List and validate selected public/private channels | `channels:read`, `groups:read` | Resolve configured IDs and safe display names. |
| Read selected public/private channel history and thread replies | `channels:history`, `groups:history` | `conversations.history` and `conversations.replies`. |
| Resolve an author/installer's display name and the installing user ID | `users:read` | `auth.test`, bounded `users.info`, and mention/participation checks. |

Do not request `users:read.email`, `search:read`, `files:read`, any `im:*` or
`mpim:*` scope, or any write scope. The scope list must be verified against
Slack's current scope reference when implementation reopens; for example,
Slack currently documents `channels:history` as permitting history/replies for
public channels to which the app has been added.

### OAuth and secret storage

The connector setup belongs in a local-backend-admin flow, not generic
`POST /streams` and not MCP:

1. A CLI command starts a loopback OAuth authorization flow, validates the
   state/PKCE values, and exchanges the callback code at the backend.
2. Store the resulting user access token encrypted through the existing
   `encrypted_secrets`/`secret_id` helpers. Keep the workspace ID, team name,
   selected channel IDs, and non-secret policy settings in `streams.config`.
3. Store a non-secret opaque locator in `streams.url`, for example
   `slack:workspace:<team_id>`, so the existing `(kind, url)` uniqueness rule
   prevents a duplicate workspace stream without leaking a token.
4. On `invalid_auth`, token revocation, missing required scope, or an
   authorization error, immediately disable the stream with a redacted reason.
   Do not retry an invalid credential and do not record bearer strings in
   `last_error`.

The client ID, client secret, and redirect registration are operator
configuration, not stream data. The client secret must be available only to the
local backend. The implementation must either use a secure localhost redirect
that Slack supports or stop and redesign the setup flow; it may not substitute a
copy/pasted token as a shortcut. Token rotation/reconnect replaces the encrypted
secret in place and resets only the Slack sync cursor, preserving documents and
ledger identities.

## Identity, mutability, and metadata

### Canonical identity

Slack timestamps are decimal strings and must always be treated as opaque text,
never floats. For a root or standalone message, canonical `external_id` is:

```
slack:v1:<team_id>:<channel_id>:<root_ts>
```

The stream's workspace ID scopes it again, but including it makes exported
identities unambiguous. A reply belongs to its root's identity via
`thread_ts`; a standalone message uses its own `ts` as `root_ts`. Reject a
message with missing/control-character/overlong team, channel, or timestamp
components rather than manufacturing an ID from text.

`source_version` is a deterministic thread revision fingerprint: root `ts`, the
latest observed reply `ts`, each message's `edited.ts` when present, message
subtype/deletion state, and reply count in canonical message order. It is a
cheap re-fetch hint, not proof that text is unchanged. `content_hash` is
calculated transiently over meaningful fetched thread material—normalized
message text/Block Kit projection, timestamps, author IDs, and deletion
markers—so it detects a change without retaining that material. It excludes poll
time, pagination cursors, display-only channel topic/purpose, and reaction
counts.

The mutable ledger already has `source_version`, `content_hash`,
`last_ingested_at`, a unique `(stream_id, external_id)`, and a stable
`document_id`; Slack must use those fields rather than introduce a parallel
message table. New/hash-changed threads call `upsert_stream_item`; a changed
version with the same hash updates safe metadata only; unchanged rows do no
pipeline work.

### Summary materialization

The adapter fetches the root plus all replies for a candidate into process
memory, then produces a deterministic, bounded summary record. It persists that
summary—not the conversation transcript—as the `AcquiredContent` supplied to
the existing ingestion pipeline. The persisted Markdown is shaped like:

```markdown
# #project — conversation updated 2026-08-19 10:22

Permalink: https://…

## Summary

- **Decision:** Ship the narrow capture flow.
- **Commitment:** A participant will add the validation fixture.
- **Open question:** None recorded.
- **References:** `ABC-123`.

## Provenance

Conversation started 2026-08-19 10:15; updated 2026-08-19 10:22; 2 messages.
```

Convert a bounded, documented subset of Block Kit rich-text/text sections and
links into temporary plain text, with `[unsupported Slack block omitted]` as a
signal to the summary step rather than invented content. Strip zero-width/control
characters, cap temporary message/thread size, and preserve ordering by `(ts,
stable tie-breaker)`. The summarizer must be structured and conservative: facts,
decisions, commitments, questions, and explicit cross-source IDs; no direct
quotes, message-by-message narration, speculation, or invented attribution.
Use a hard output cap (proposed 2,000 characters) and fail/quarantine rather
than persist a malformed or unbounded result.

The fetched thread body exists only until the source-version/hash, triage, and
summary result have been committed or discarded. The persisted `raw_content`,
`normalized_content`, chunks, and generated Hermione summary contain only the
structured Slack conversation summary. The generic later pipeline may summarize
that record again, but must never receive the fetched transcript.

`Document.source_meta["slack"]` is versioned and contains only data needed for
provenance and filtering:

```json
{
  "schema_version": 1,
  "team_id": "T123",
  "team_name": "Example",
  "channel_id": "C123",
  "channel_name": "project",
  "channel_is_private": false,
  "root_ts": "1724087700.000100",
  "message_count": 2,
  "created_at": "2026-08-19T17:15:00Z",
  "updated_at": "2026-08-19T17:22:00Z",
  "permalink": "https://example.slack.com/archives/C123/p1724087700000100",
  "participation_reason": "direct_mention",
  "thread_state": "active"
}
```

Do not store tokens, OAuth client details, user email addresses, complete member
lists, author/message text, response headers, unfetched file URLs, or Slack API
pagination cursors in document metadata. The cursor stays on `streams`; API
diagnostics stay bounded and redacted.

### Edits and deletions

Current-state fidelity is the v1 rule, not version history:

- An edited root or reply regenerates the same document's persisted summary
  when the transient content hash changes. Metadata-only channel/display churn
  does not re-enrich.
- A deleted reply is omitted from the next regenerated summary and records a
  non-content deletion marker in metadata. If it leaves the thread empty,
  process it as a deleted root.
- A deleted root deletes the Hermione document (and cascading chunks, summary,
  entities, and links), clears `ledger.document_id` and retained content, and
  records a terminal `rejected` ledger row with `decided_by_rule =
  "slack_deleted"`. The ledger retains only identity, timing, and a redacted
  deletion reason so future duplicate delivery is harmless.
- Polling cannot promise immediate delete/edit detection. The rolling
  reconciliation window below is the v1 freshness bound. The setup copy must
  make this clear; regulated or deletion-sensitive channels are not v1
  candidates.

This requires generalizing the current ledger/document deletion and quarantine
admission paths beyond their IMAP-only assumptions before Slack work begins.

## Sync, cursor, backfill, and rate limits

### Polling model

Slack v1 uses the existing one-minute scheduler, `poll` queue, per-stream
Postgres advisory lock, health fields, and force-poll endpoint. A Slack stream
is due every **15 minutes** (or a user-selected slower interval); it is not a
message-by-message ingest path. Each due snapshot run:

1. Resolves the encrypted user token, calls `auth.test`, and verifies the
   expected workspace ID before any history request.
2. Lists/validates only configured channel IDs, rejecting a deleted, inaccessible,
   unapproved type, or cross-workspace channel without widening selection.
3. Calls `conversations.history` per selected channel using the saved cursor and
   a small inclusive overlap. It discovers recently active standalone/root
   conversations and persists their body-free ledger work items before advancing
   the page cursor. It then claims pending work FIFO; only claimed eligible roots
   are hydrated through paginated `conversations.replies` into temporary memory.
4. Performs a bounded rolling reconciliation of recently captured roots even if
   no new message arrives. This catches recent edits/deletes/replies that an
   append-style history cursor cannot reliably reveal.
5. Runs deterministic eligibility, applies the complete-thread limit, computes
   a transient hash, then makes a bounded thread summary. The classifier/policy
   decides whether that summary is indexed, quarantined, or rejected; the
   mutable upsert path receives the summary alone. It advances a channel cursor
   only after its candidate identities are durable, and commits successful poll
   health after all selected channels complete their bounded discovery/claim
   work. Remaining FIFO `pending` candidates are intentional backlog, not a
   failed poll or a reason to hold the history cursor open.

`streams.cursor` is versioned and per-channel, never a single workspace-wide
timestamp:

```json
{
  "schema_version": 1,
  "channels": {
    "C123": {
      "history_cursor": "opaque-Slack-cursor-or-null",
      "high_water_ts": "1724087700.000100",
      "reconcile_before_ts": "1723482900.000100",
      "backfill_complete": true
    }
  },
  "next_channel_index": 0
}
```

Never compare opaque cursor values lexically. A discovered root first becomes a
durable, body-free `StreamTriageLedger` work item with
`disposition = pending` and `decided_by_rule = "slack_snapshot_pending"`.
Its `message_ref` contains only `team_id`, `channel_id`, `root_ts`, discovery
time, and a reply-count/version hint—never message text or author data. This is
the FIFO snapshot worklist, ordered by discovery time then ledger ID.

For each history page, persist every valid candidate identity (or its explicit
non-content `skipped`/`rejected` decision) before committing that page's Slack
cursor. The next due run claims up to the snapshot budget from the oldest Slack
pending rows, hydrates those roots, and moves each to `indexed`, `quarantined`,
or `rejected`. Thus a page with more than 20 candidates can advance safely: its
overflow remains in the ledger and is resumed before newer work. A crash before
the ledger writes leaves the page cursor unchanged; a crash after them leaves
replay-safe pending identities. Pending rows must be scoped to `StreamKind.slack`
so the selective-email capture claim path cannot interpret them as mail.

Use `high_water_ts` plus an inclusive overlap as a recovery fence for timestamp
ties and a crash between remote fetch and cursor commit. Resetting a cursor
restarts only the approved bounded backfill/reconciliation horizon; it does not
delete existing documents or expand to all history. Reset must not clear the
durable Slack pending worklist; an explicit disable/delete is the only operation
that abandons it.

The reconciliation window is **7 days** by default and must remain bounded by a
hard cap. A manual local-admin `resync-recent` may restart that same window. A
full historical re-scan is not a v1 repair tool. The plan accepts that edits or
deletions older than the window may remain locally until a future event-delivery
or explicit reconciliation design is approved.

### Rate and work budgets

Slack's current method limits are per method and workspace, and a `429` supplies
`Retry-After`. Treat that header as authoritative, persist a per-stream
`not_before` timestamp in the cursor/operational state, and make the next
scheduler pass skip the stream until then. A rate limit is transient: it must
not increment the permanent-auth failure count or advance a page cursor.

The current documentation also distinguishes internal apps from distributed
non-Marketplace installs; implement conservative budgets anyway, because limits
can change and `conversations.replies` can dominate a noisy channel:

| Budget | Default | Purpose |
|---|---:|---|
| Selected channels | 3 | Enforces intentional scope. |
| Initial roots/channel | 100 | Bounded first backfill. |
| History pages/channel/poll | 2 | Leaves time for thread hydration. |
| Candidate thread snapshots/poll | 20 | Caps replies calls, summarization, and local work. |
| Replies/message count per thread | 100 | Avoids a single long discussion dominating a poll. |
| Reconciliation roots/poll | 20 | Bounded current-state repair. |
| Temporary thread text before summary/classifier | 12 KiB | Limits non-persisted model input. |
| Persisted thread summary | 2 KiB | Ensures the corpus never becomes a Slack transcript. |

Settings own defaults and hard caps; a stream can only reduce them. The adapter
must use Slack cursor pagination, exponential backoff with bounded jitter for
transport/5xx failures, and the supplied `Retry-After` for 429. `invalid_auth`,
`token_revoked`, `missing_scope`, and workspace mismatch disable immediately;
403/429-like temporary policy errors follow the existing failure/backoff policy
only after being classified without logging response bodies. An individual bad
conversation is isolated and does not block other cursored items forever.

### Oversized-thread policy

The 100-message cap is a correctness boundary, not a best-effort truncation.
Before fetching replies, inspect Slack's root-level reply count. If a root plus
its replies would exceed the cap, do not fetch a partial page, produce a partial
summary, or compute a hash over an incomplete thread. Instead:

1. Write/update a terminal `rejected` ledger row with
   `decided_by_rule = "slack_thread_over_limit"`, a count/version hint, and no
   message payload.
2. If a previously indexed thread crosses the cap, purge its document and
   derived rows before recording that decision, so Hermione never presents a
   stale summary as current.
3. Keep only the stable identity, count/version hint, timestamp, and rule. A
   future product-approved cap increase plus an explicit `resync-recent` is
   required to reconsider it; it does not silently resurrect under the v1
   budget.

Consequently, every indexed Slack summary is based on the complete current
thread within the approved cap, and its version/hash may legitimately cover
every fetched message. This deliberately trades coverage of very long threads
for a truthful summary and predictable rate/model use.

## Triage and privacy defaults

### Deterministic admission first

Slack requires a stream-specific policy; reuse the triage separation of
classifier scores from deterministic policy but do not reuse email headers or
assume the current `EmailTriageConfig` schema fits. Introduce a typed Slack
triage configuration only when the eligibility gate is met.

The v1 default order is:

1. **Scope and identity:** allow-listed channel; no DM/shared/external channel;
   message has valid identity; root is within backfill/reconciliation bounds.
2. **Participation signal:** installer authored/replied, was directly mentioned,
   or root is explicitly included. Otherwise record a non-content `skipped`
   ledger decision; do not retain message content or invoke a model.
3. **High-precision rejects:** Slack system/bot subtypes, empty/emoji-only
   content, configured bot/user deny IDs, configured channel deny IDs, and
   locally recognizable automated noise. Keep only the reason and identity.
4. **Deterministic admits:** configured author/channel allow IDs and threads
   containing a configured GitHub/Jira reference. These rules are visible,
   per-stream, and user-controlled; they are not an invisible global allow-list.
5. **Summary classifier + policy:** surviving temporary content produces a
   neutral, independently scored structured summary with labels such as
   `decision`, `needs_reply`, `urgent`, `reference`, `informational`, and
   `promotional_or_noise`. The policy admits clear decision/reference/action
   summaries, quarantines uncertain summaries, and never lets the LLM
   hard-reject.

The initial prompt must return only a bounded structured summary, these labels,
and a short rationale suitable for storage—never raw quotes, message-by-message
output, or a final disposition. Thresholds, labels, allow/deny IDs, channel
limit, summary length, and classifier enablement live in safe stream config with
an explicit policy/classifier version. Default uncertain outcome is
**quarantine**, not index and not reject.

### Quarantine recovery

The ledger's present `message_ref` and admit flow are email-shaped (`subject`,
`from`, IMAP re-fetch). Before shipping Slack quarantine, make the retention
contract provider-neutral:

- Quarantined Slack rows retain only the same bounded structured summary and
  rationale that an admitted item would store—never a normalized thread
  projection or fetched messages. Do not depend on a later remote re-fetch,
  because messages can be edited/deleted or Slack retention can vary.
- The quarantine API/UI exposes summary title/channel, snapshot timestamp,
  summary preview, labels, scores, and rule through source-neutral fields; it
  must not label a Slack root as an email subject/sender or expose raw messages.
- Admitting materializes that retained summary under the stable thread external
  ID. Reject/undo preserves the same audit semantics as existing quarantine. A
  post-quarantine remote deletion takes precedence: purge the stored summary,
  clear any document, and record `slack_deleted`.

### Privacy, redaction, and data boundaries

- The selected channels are treated as sensitive corpus scope. Setup displays
  their names only locally, stores IDs as configuration, and requires explicit
  selection; it never defaults to every channel visible to the token.
- Store only the user IDs needed for participation checks. Do not persist author
  display names, email addresses, presence, full profile fields, member lists,
  raw messages, or messages from unselected conversations.
- Never log Authorization headers, OAuth codes/tokens, client secrets, raw API
  bodies, thread text, permalink query strings, or unbounded Slack errors.
  Sanitize `last_error`, task arguments, exceptions, test recordings, and UI
  telemetry using the existing secret-redaction discipline.
- Only the generated Slack conversation summary is locally searchable and
  passed to the configured enrichment provider. The temporary fetched thread is
  sent to the configured summary model. Setup must clearly distinguish local
  Ollama from an OpenRouter configuration; a user who chooses a remote provider
  is choosing to send the selected-channel thread to that provider transiently
  for summarization, even though Hermione retains only the summary.
- Respect the provider's current authorization and retention outcomes: do not
  try to retrieve inaccessible/private/external content through another API, and
  purge detected deletions as described above. The bounded-poll limitation is
  surfaced before connection, not hidden in a privacy policy.

## Cross-source behavior

Slack documents participate in ordinary hybrid retrieval, summaries, entities,
and `same-topic` links after admission. Their `source_name` is `slack`, and
existing source/stream filters should distinguish `source_type="slack"` and
`stream_kind="slack"` without changing core query semantics.

V1 adds only deterministic, evidence-backed reference links:

- A persisted Slack summary containing an existing Jira key creates an
  idempotent `references` link to the matching Jira document.
- A persisted summary containing an existing `owner/repo#number` reference
  creates an idempotent `references` link to the matching GitHub PR document.
- The evidence is the exact bounded matching text, and resolution is scoped to
  already-ingested target documents. No LLM-generated link and no reverse link
  are invented if the source text does not contain a reference.

This requires an explicit extension of `graph.service.extract_cross_source_links`.
Today that function returns unless the source stream is GitHub or Jira; the Slack
implementation must add a `StreamKind.slack` branch that parses the **persisted
summary text only**, collects both Jira keys and GitHub references, resolves
each set independently to the corresponding target stream kind, and writes the
same idempotent `references` links. It must not inspect the transient fetched
thread or infer references the summary did not retain.

The change is deliberately one-way from Slack to GitHub/Jira. It does not attempt
to match Slack links to every source, make people into durable Slack-account
entities, or treat a linked URL as permission to ingest its target.

## Required implementation shape when reopened

The current code has no `StreamKind.slack`, Slack source seed, adapter,
credentialed Slack setup endpoint, source icon, or connector card. Reopening
the work requires a single coherent implementation plan, not opportunistic
enum-only support.

| Area | Required change |
|---|---|
| Schema/models | Add `slack` to the Postgres stream enum and `StreamKind`; seed `sources.name = 'slack'` idempotently; validate typed Slack config. Add only the generic retention/deletion fields proven necessary for provider-neutral quarantine, not a Slack message mirror table. |
| Adapter | A small async HTTP adapter behind a testable protocol: OAuth/token validation, selected-channel validation, cursor pagination, temporary root/reply hydration, deterministic Block Kit-to-text projection, identity/version/hash, bounded structured-summary generation, permalink construction, and redacted error mapping. Use `httpx`; do not add a Slack SDK unless it materially simplifies OAuth/error semantics. |
| Mutable service | Re-use stream lock, ledger write/upsert, metadata-only update, document reprocessing, health/backoff, and reset cursor. Add body-free Slack pending-work claims so every discovered root is durable before cursor advance and FIFO snapshot work resumes within the 20-thread budget. Ensure only the generated summary reaches ingestion/persistence; generalize terminal remote deletion and over-limit cleanup so documents/derived summaries and quarantined summaries are removed safely. |
| Triage | Add typed Slack policy/summary configuration and source-neutral quarantine presentation/admission. Keep eligibility before reply hydration where possible, never retain a raw transcript, and never make broad capture the default. |
| Workers | Dispatch `StreamKind.slack` from `poll_stream`; use existing `poll` queue and no socket listener. Enforce the 15-minute minimum cadence, persisted `not_before`, FIFO pending-work claims, and work budgets so a rate-limited stream does not hot-loop or skip overflow. |
| Cross-source linker | Extend `extract_cross_source_links` with a Slack-summary branch: parse both existing Jira-key and GitHub-reference patterns from persisted Slack summary text, resolve each against its matching target stream kind, and preserve existing idempotency/evidence behavior. |
| API/CLI/MCP | Add narrow local-admin OAuth create/reconnect contracts plus safe list/status/poll/reset/delete behavior. Generic stream creation stays RSS-only. No Slack setup/rotation through MCP; remote/split clients receive an explicit unsupported/admin-only response. |
| UI | Add a Slack source registry entry and a gated Command Center setup state only after the backend contract exists. The form is a channel-selection/consent flow, not a token text box. Settings exposes safe health, selected-channel count/names as approved, mode, and disable/remove. |
| Docs/ops | Document Slack app manifest/scopes, OAuth redirect/operator setup, rate-limit behavior, privacy notice, reconnection, and bounded-delete freshness. Do not claim Marketplace or SaaS support. |

## Acceptance criteria

- The eligibility gate has recorded lower-noise triage evidence and explicit
  product approval before any Slack migration or API is merged.
- A user can connect one locally administered workspace through read-only OAuth,
  select at most the approved channel cap, and never submit/store a token in a
  generic stream config, MCP call, browser persistence, logs, or API response.
- A selected qualifying root/reply conversation becomes one `source=slack`
  document with the documented identity, metadata, permalink, bounded structured
  summary, and a ledger row. Raw Slack messages/transcripts are neither documents
  nor persisted content. An unselected channel, DM, or non-participating thread
  is never retained.
- Re-polling unchanged data produces no duplicate document and no enrichment.
  A reply/text edit regenerates the same summary document ID exactly once;
  metadata-only channel/display churn avoids enrichment. A detected deleted
  reply is omitted from the next summary, and a detected deleted root purges the
  document and retained summary while preserving only safe ledger identity/reason.
- The 7-day/100-root bounded backfill and 7-day reconciliation are enforced;
  cursor crash/retry, timestamp ties, pagination, a 429, and a page with more
  than 20 candidates never skip a durable candidate or advance a cursor before
  its body-free pending work item is written. FIFO pending work resumes on later
  snapshots.
- A root with more than 100 messages is deterministically rejected without
  fetching/retaining a partial thread or presenting a partial summary. If it had
  a prior summary, that document is purged when the over-limit state is detected.
- Default triage admits only clear participation/direct-mention or explicit
  include candidates under visible rules, quarantines uncertainty, and hard
  rejects only tested deterministic noise. Slack quarantine can be reviewed,
  admitted, rejected, and undone from its stored summary without IMAP-specific
  assumptions or raw-message retention.
- Slack items are filterable/searchable in existing Library/Ask surfaces and
  the extended cross-source linker creates idempotent GitHub/Jira `references`
  links only when their persisted summary text contains resolved references.
- The real-stack test suite uses a local fake Slack API and fake model boundary;
  no external workspace, OAuth credential, or live model is needed for CI.

## Validation matrix

| Layer | Deterministic evidence |
|---|---|
| Migration/model | Upgrade from the current sole Alembic head adds `slack` safely, seeds the source once, validates config limits/types, and preserves existing stream enum/source behavior. Downgrade strategy is documented for Postgres enum constraints. |
| OAuth/secrets | Fake OAuth authorization/token exchange proves PKCE/state validation, workspace binding, encrypted storage/rotation, safe response serialization, disabled-on-revocation behavior, and redaction of token/code/client-secret shaped strings. |
| Slack adapter | Fixture tests cover channel allow-list/type/access checks, opaque timestamp identity, standalone/root/reply mapping, page cursors and timestamp overlap, pagination, transient rich-text projection, temporary-text and persisted-summary caps, permalink construction, edits, reply deletion, root deletion, malformed payload isolation, and stable version/hash output despite response ordering. A 101-message root is rejected from root metadata without a replies fetch; a 100-message root is fully hydrated and hashed. |
| Rate/backoff | Scripted 429 with `Retry-After`, 5xx, malformed JSON, timeout, `invalid_auth`, `missing_scope`, cursor crash boundaries, and a history page with more than 20 roots prove correct `not_before`, retry/disable, health, body-free pending persistence before cursor advance, FIFO resume on the next snapshot, and no-hot-loop behavior. Test both conservative internal-app budgets and the documented low-limit fallback. |
| Triage/ledger | Unit and service tests prove no retention for out-of-scope/non-participating roots; allow/deny/automated-noise rules; summary/policy separation; uncertain summary quarantine; source-neutral review/admit/reject/undo; content-hash/metadata-only/reprocess gates; pending Slack work never enters email capture; terminal deletion/over-limit cleanup; and that neither documents nor ledger payloads contain raw Slack messages. |
| Cross-source links | Graph-service tests prove the new Slack branch reads persisted summary text only, finds Jira and GitHub patterns in the same summary, creates resolved links to both target kinds with existing idempotency/evidence rules, and neither creates links for transient-only references nor regresses GitHub/Jira behavior. |
| Worker/services | Poll dispatch, advisory lock, reset/reconnect, bounded fair channel rotation, partial-channel failure handling, retry idempotency, and regressions for RSS/email/GitHub/Jira all pass. |
| API/CLI/MCP | Contract tests prove generic creation and MCP cannot accept Slack credentials; local-admin OAuth/create/reconnect is narrow; list/poll/reset/delete outputs are secret-free; and split/remote mode rejects setup with actionable admin-only messaging. |
| Web unit | Data-client/mock/type tests and component tests cover consent/scope copy, selected-channel caps, validation/error focus, disabled/reconnect state, source badges/filtering, and absence of secret/workspace-sensitive values from rendered status. |
| Real-stack E2E | Disposable Postgres, local fake Slack API, fake OAuth exchange, worker, API, web, and fake model: connect, select a channel, observe the 15-minute snapshot cadence and bounded backfill, resume overflow candidates after a 20-thread run, reject a 101-message root without persisting a partial summary, see only an admitted conversation summary in Library, quarantine/admit a summary, edit/reply/delete it, verify Slack-to-GitHub/Jira references, force a 429/retry, and verify no secret or raw Slack message appears in database/UI/API/log artifacts. |
| Full regression | Run focused Python and web tests, `task check`, and the repository E2E command. Live Slack/OAuth/model tests remain manual operator smoke tests and are not CI requirements. |

## Product decisions required on reopening

1. **Gate approval:** What lower-noise triage observation period and correction
   evidence are sufficient to let a high-noise source consume the enrichment
   queue? Approve the recommendation to keep Slack deferred until this is
   recorded.
2. **Access model:** Approve a locally owned, internal Slack app with
   user-token OAuth and selected channels only. Do not substitute a bot token,
   copied token, Marketplace distribution, or workspace-wide admin access.
3. **Coverage and freshness:** Approve one workspace/three selected channels,
   a 15-minute minimum snapshot cadence, 7-day/100-root initial backfill,
   7-day bounded reconciliation, polling only, and the disclosed limitation for
   edits/deletions older than that window.
4. **Thread/retention semantics:** Approve one current-state structured summary
   per root thread, no version history or raw-message retention, deleted-root
   purge on detection, and summary-only quarantine payloads. Channels requiring
   immediate/legal deletion guarantees remain out of scope.
5. **Triage default:** Approve participation/direct mention/explicit include as
   the default capture signal, capture mode as default presentation, and
   quarantine rather than classifier hard rejection for uncertain threads.
6. **Sensitive-content boundary:** Approve local storage/search of admitted
   selected-channel summaries only, with the disclosure that temporary selected
   channel content is sent to the configured summary model. Exclude DMs,
   external/shared channels, attachments, user emails, and full-profile/workspace
   export.

Until these decisions and prerequisites are satisfied, this file remains a
deferred design document under `docs/plans/`.

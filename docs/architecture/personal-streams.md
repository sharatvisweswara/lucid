# Personal streams

Milestone 3 expands the corpus from one-shot items (a URL, a file, a note you
hand the system once) into ongoing sources that keep producing new items over
time: RSS feeds, email, and calendar. This document describes the general model
those sources share, then the specifics of the first two: RSS feed ingestion and
email (IMAP). Calendar follows the same model and is left for a later pass.

The aim is to add as little new machinery as possible. Everything a stream
produces should become an ordinary document and flow through the existing
pipeline (chunk → embed → summarize → extract entities → compute links) without
changes to that pipeline. The new parts sit *upstream* of acquire: they decide
*when* to look, *what* is new, and *how* to turn each new item into raw content
the existing acquire/normalize stages already understand.

## What a stream adds over one-shot ingestion

Today's flow is pull-once. The CLI or MCP server calls `ingest_url` /
`ingest_file` / `ingest_note`, which acquires content, creates a `Document`, and
runs `ingest_and_process` to completion. There's no notion of a source that
should be revisited.

A stream is a source that must be revisited on a schedule and that re-delivers
items you've already seen. That introduces four concerns the current code
doesn't handle:

| Concern | Why it's new | Where it lives |
|---|---|---|
| Subscription state | The system must remember *what* to poll and *how often* | New `streams` table (a subscription registry) |
| Scheduling | Something must wake up periodically and poll each subscription | Recurring background jobs (procrastinate) |
| Deduplication | Feeds re-list old items every fetch; email and calendar resync | A stable external id per item, checked before ingest |
| Incremental fetch | Refetching everything each cycle is wasteful and slow | Per-subscription cursor/state (ETag, last-seen timestamp, sync token) |

Once those are handled, each genuinely new item is fed to the existing pipeline
unchanged.

## The stream lifecycle (general model)

Every stream type follows the same shape. Only the acquire and parse steps
differ per source family.

```mermaid
flowchart TD
    A[Scheduler fires periodic poll job] --> B[Load subscription + saved cursor]
    B --> C[Fetch from remote source\nusing cursor for incremental read]
    C --> D{For each candidate item}
    D --> E[Compute stable external id]
    E --> F{Seen before?}
    F -->|yes| D
    F -->|no| G[Acquire item content\nas AcquiredContent]
    G --> H[ingest_and_process\nexisting pipeline]
    H --> I[Record external id as seen]
    I --> D
    D --> J[Update subscription cursor + poll stats]
    J --> K([Done until next interval])
```

The five general stages:

1. **Register.** A subscription is created once (a feed URL, an email account,
   a calendar). It records where to poll, the desired interval, and an
   enabled/disabled flag. Stored in the `streams` table.

2. **Schedule.** A recurring background job periodically enqueues a poll for
   each enabled subscription. procrastinate is already the task queue; it can
   run periodic tasks, so no new scheduling dependency is required. The worker
   process (`hermione worker run`) must be running for streams to advance,
   which is a behavioral change from today's synchronous CLI ingestion.

3. **Discover and deduplicate.** A poll fetches candidate items, computes a
   stable external id for each (feed entry guid, email Message-ID, calendar
   UID), and discards ids already ingested. This keeps the corpus free of
   duplicates across the unlimited number of times a source re-lists an item.

4. **Materialize.** Each new item is turned into an `AcquiredContent` (the same
   dataclass `acquire_url`/`acquire_file`/`acquire_note` already return),
   carrying raw bytes, a content type, a title, and source-specific metadata.
   This is the only adapter code each stream type needs to write.

5. **Fan out.** Each materialized item goes through `ingest_and_process` exactly
   as a manually ingested document does. From that point it's indistinguishable
   from any other document for retrieval, summarization, and graph purposes.

## New persistent state

Two pieces of state are added. Both are small and additive; no existing table
changes shape, only `documents` gains optional columns.

### `streams` — the subscription registry

One row per subscribed stream. The name is deliberately generic: this table holds
RSS feeds now and email accounts and calendars later, so a feed-specific name
would be wrong for the email and calendar rows. Type-specific configuration lives
in a JSONB column rather than a wide fixed schema. (Distinct from the existing
`sources` table, which is a content-type lookup of `url`/`file`/`note`/`rss`.)

| Column | Purpose |
|---|---|
| `id` | Primary key |
| `kind` | `rss`, `email`, `calendar` |
| `url` / locator | Feed URL, account address, calendar id |
| `title` | Human label, often discovered from the source |
| `enabled` | Whether the scheduler should poll it |
| `interval` | Desired poll cadence (or a global default) |
| `config` (JSONB) | Type-specific connection settings (e.g. IMAP host/port/TLS, mailbox list) |
| `secret_ref` (nullable) | Keyring lookup id for credentials; never the credentials themselves. Null for sources that need none (RSS) |
| `cursor` (JSONB) | Incremental-fetch state: ETag, Last-Modified, last-seen timestamp, IMAP UID, sync token |
| `last_polled_at`, `last_success_at` | Observability |
| `consecutive_failures`, `last_error` | Backoff and surfacing broken sources |
| `created_at` | Provenance |

`secret_ref` holds only a reference. The actual credential lives in the OS
keyring (Keychain on macOS, Secret Service on Linux, Credential Locker on
Windows), accessed through the `keyring` library. Nothing secret is ever written
to Postgres or to logs.

### Item identity and dedup

Each ingested stream item needs a stable external id so re-delivery is
recognized. The lightweight option is two nullable columns on `documents`:

- `stream_id` (FK to `streams`, null for manually ingested docs)
- `external_id` (the source's own item id)

with a unique index on `(stream_id, external_id)`. A dedup check becomes a single
indexed lookup before ingest. This avoids a separate join table while keeping
manual ingestion untouched (both columns stay null).

## Task queue: Procrastinate

Streams need durable background jobs, recurring scheduling, and a way to run
cheap polling concurrently while serializing expensive enrichment. The queue is
**Procrastinate** (already a dependency, already wired in `hermione.workers`).
The reasoning and the alternatives considered are recorded in the decision below;
the rest of this document treats Procrastinate as fixed.

The capabilities the stream model depends on, all present in the installed
version (3.8.1):

| Need | Procrastinate mechanism |
|---|---|
| Recurring polls | `@app.periodic(cron=...)` periodic tasks (cron via croniter) |
| Separate poll vs ingest work | Per-task `queue=` routing |
| Concurrent polling, serial ingest | Per-worker `queues=[...]` selection and `concurrency=N` |
| No new infrastructure | Postgres-backed; uses the existing `psycopg` (v3) connection |

## Scheduling and the worker

Streams require a running background worker; the synchronous `asyncio.run` path
the CLI uses for manual ingestion isn't enough because nothing would trigger
polls. The model:

- A periodic task (the "scheduler tick"), declared with `@app.periodic`, runs on
  a cron interval, lists enabled feeds whose next poll is due, and enqueues one
  poll job per feed onto the `poll` queue.
- Each poll job is independent and isolated. A feed that errors or hangs fails
  its own job and increments its failure counter; it doesn't block other feeds
  or the scheduler.
- Polls enqueue per-item ingest work onto the `ingest` queue. Because
  `ingest_and_process` already commits per document, a feed that yields ten new
  items produces ten independent units of work, and a failure on one item doesn't
  roll back the others.

The new periodic and poll tasks live alongside `process_url` and friends in the
`hermione.workers` package (already covered by the app's `import_paths`).

### Queue topology and local-model concurrency

Enrichment runs against a local LLM, so only one document may be enriched at a
time. Polling, by contrast, is cheap network I/O and benefits from running many
feeds at once. Those two needs are split across two queues:

| Queue | Work | Worker concurrency |
|---|---|---|
| `poll` | Scheduler tick + per-feed fetch/parse/discover; enqueues ingest jobs | `> 1` (parallel polling) |
| `ingest` | Per-item embed / summarize / extract against the local LLM | `1` (serialized at the model) |

Concurrency in Procrastinate is per-worker, not per-queue, so this maps to two
worker processes: one started with `queues=["poll"]` at higher concurrency, one
with `queues=["ingest"]` at `concurrency=1`. The `ingest` worker's single slot
(`WORKER_CONCURRENCY = 1`, enforced by a semaphore) is the mechanism that
guarantees one document through the LLM at a time. To keep operations simple
early on, both queues can be served by a single `concurrency=1` worker; that
preserves correctness but serializes polling, and is the easy first step before
splitting the workers.

> **Note — manual ingestion bypasses this.** The CLI and MCP `ingest_*` paths
> don't go through the queue today; they call `ingest_and_process` in-process and
> synchronously. Two concurrent manual ingests, or a manual ingest overlapping a
> stream poll, can run more than one document against the local LLM at once and
> potentially violate the single-document limit. This isn't being addressed now:
> manual CLI/MCP ingestion is rare and the streams design is the priority. The
> eventual fix is to route manual ingestion through the `ingest` queue so every
> path shares the one worker slot, but it's out of scope for this milestone.

## Integration with existing features

The point of routing everything back into `ingest_and_process` is that the rest
of the system needs no stream awareness.

| Feature | How stream items participate |
|---|---|
| Hybrid retrieval | Feed items are documents with chunks and embeddings; vector + full-text + metadata search already cover them |
| Source filtering | `search(..., source_type="rss")` works as soon as feed items are tagged with a source named `rss` (the query service filters on `Source.name`) |
| Summaries | Generated per document by the existing summarize stage |
| Entities | Extracted post-ingest by the existing non-fatal entity stage |
| Cross-source links | `compute_document_links` already creates `same-topic` links between any two documents sharing entities, so a new RSS article automatically links to a PDF or note on the same subject |
| Status model | `pending → processing → ready / failed` applies unchanged per item |

The roadmap's "cross-source relationship discovery (e.g. an email references a
document discussed in a meeting)" mostly falls out of this for free at the
shared-entity level. Richer reference/discussion link types are a separate
enrichment concern and can be layered on later without changing the stream
machinery.

### Source-specific metadata

The `documents.source_meta` JSONB column already exists and is the right home
for what the roadmap calls "source-specific metadata preservation (threads,
senders, attendees, dates)." Each stream type populates it with its own fields.
Retrieval can already surface `source_meta`, and it gives later milestones
(timeline views, per-feed filtering) the data they need without schema changes.

## RSS feed feature

RSS is the simplest stream type and validates the general model end to end. It
introduces no new enrichment, only acquisition.

### Parsing dependency

Add `feedparser` (the standard Python RSS/Atom library). It handles the format
variation across RSS 2.0, Atom, and the many malformed feeds in the wild, and
exposes per-entry ids, links, timestamps, and authors uniformly.

RSS and Atom are not distinguished. feedparser normalizes both dialects into one
object model, so the acquire adapter never branches on format. A single
`kind = rss` covers Atom feeds too — `kind` names the subscription family (how we
poll and parse), not the XML dialect. The one place the dialects diverge for us
is item identity: Atom's `<id>` is required while RSS's `<guid>` is optional, so
the dedup key is `entry.id` with a fallback to `entry.link`. The detected format
(feedparser's `d.version`, e.g. `atom10`/`rss20`) can be stored in `source_meta`
for diagnostics without affecting any logic.

### Poll flow

```mermaid
flowchart TD
    A[Poll RSS feed] --> B[Conditional GET\nwith stored ETag / Last-Modified]
    B --> C{304 Not Modified?}
    C -->|yes| D[Update last_polled_at, stop]
    C -->|no| E[feedparser parses entries]
    E --> F{For each entry}
    F --> G[external_id = entry guid or link]
    G --> H{Already ingested?}
    H -->|yes| F
    H -->|no| I[Acquire full article via entry link]
    I --> J[ingest_and_process\nsource = rss]
    J --> F
    F --> K[Save new ETag / Last-Modified to cursor]
```

### Content acquisition decision

RSS entries carry inline `summary`/`content`, but it's frequently truncated or
boilerplate. The better corpus content is the linked article. The recommended
approach reuses what already exists:

1. Follow the entry's link and acquire it with the existing `acquire_url`, which
   routes HTML through trafilatura in `normalize`. This yields clean article
   text identical to manually ingesting that URL.
2. Fall back to the entry's inline `content`/`summary` when there's no link, the
   fetch fails, or extraction comes back empty.

This means an RSS article and the same article ingested by hand produce
equivalent documents, differing only in `source_meta` and source tagging.

### Deduplication and conditional fetch

- **Item dedup:** `external_id` = the entry's `id`/guid, falling back to its
  link. Checked against `(stream_id, external_id)` before any fetch, so seen
  entries cost one index lookup and no network call.
- **Feed-level efficiency:** store the feed's `ETag` and `Last-Modified` in the
  subscription cursor and send them as conditional headers. A `304` ends the
  poll immediately.

### Metadata captured

Into `source_meta` per item: feed title, `stream_id`, entry author,
published/updated timestamps, original link, and entry categories/tags. These
support per-stream filtering and later timeline views.

### Backfill and retention

- **On add:** process the most recent N entries currently in the feed (a bounded
  backfill) rather than the entire history, which most feeds don't expose anyway.
- **Retention:** feed items are ordinary documents and persist. A retention or
  pruning policy is an open question (below), not required for the first cut.

### Error handling and backoff

- A feed that fails to fetch or parse increments `consecutive_failures` and
  records `last_error`; the poll job fails in isolation.
- After a threshold of consecutive failures, auto-disable the feed (or widen its
  interval) so a dead feed stops consuming poll cycles. Surfaced via the CLI/MCP
  feed list so the user can see and re-enable it.
- A single bad entry within an otherwise healthy feed fails only that item's
  ingest; the rest of the batch proceeds.

## Email feature (IMAP)

Email is the second stream type. It reuses the whole stream model — a `streams`
row, the scheduler tick, poll jobs, per-item ingest, dedup columns — and only
adds an IMAP acquire adapter plus credential handling. Each message becomes a
document and flows through the existing pipeline unchanged.

### Scope

IMAP only, for now. No OAuth/provider APIs (Gmail, Graph), no POP3, and no
sending (SMTP). The system reads mail; it doesn't manage a mailbox. Provider
APIs and push (IMAP IDLE) are deferred (see open questions).

### Credentials and the keyring

This is the one genuinely new concern email adds. Credentials must never touch
Postgres or logs.

- The `streams` row stores `secret_ref` only — a stable lookup id (for example
  `hermione/imap/<stream_id>`).
- The password or app-specific password lives in the OS keyring via the `keyring`
  library. On macOS that's the Keychain; the same code uses Secret Service on
  Linux and Credential Locker on Windows, so no platform branching is needed.
- A poll resolves `secret_ref` to the live credential at connection time and
  holds it only in memory for that connection.
- `config` (JSONB) holds the non-secret connection settings: host, port, TLS
  flag, username, and the mailbox(es) to sync (default `INBOX`).

### Libraries

`keyring` for credential storage, and an IMAP client for fetching. The pipeline
is async, so an async IMAP client (`aioimaplib`) is the natural fit; the stdlib
`imaplib` run in a thread executor is an acceptable fallback. Message parsing
uses the standard-library `email` module — no extra dependency.

### Poll flow

```mermaid
flowchart TD
    A[Poll email stream] --> B[Resolve secret_ref via keyring]
    B --> C[IMAP connect + login over TLS]
    C --> D[Select mailbox]
    D --> E{UIDVALIDITY changed?}
    E -->|yes| F[Reset stored UID cursor]
    E -->|no| G[Search UIDs greater than last-seen]
    F --> G
    G --> H{For each new UID}
    H --> I[Fetch RFC822 message]
    I --> J[external_id = Message-ID\nfallback UIDVALIDITY:UID]
    J --> K{Already ingested?}
    K -->|yes| H
    K -->|no| L[Parse headers + body\ninto AcquiredContent]
    L --> M[ingest_and_process\nsource = email]
    M --> H
    H --> N[Save highest UID + UIDVALIDITY to cursor]
```

### Incremental fetch

IMAP's own sequencing is the cursor. Per mailbox, store `UIDVALIDITY` and the
highest seen `UID`. Each poll selects the mailbox, checks `UIDVALIDITY` (a change
means the server renumbered and the cursor must reset), then fetches only UIDs
above the last seen. This is the email analog of RSS conditional GET: no full
re-scan once the stream is established.

### Deduplication

`external_id` = the message's `Message-ID` header, which is globally stable and
survives across mailboxes and `UIDVALIDITY` resets. Fall back to a
`UIDVALIDITY:UID` composite when a message lacks `Message-ID`. Checked against
`(stream_id, external_id)` before ingest, same as RSS.

### Content acquisition

Fetch the raw RFC822 bytes and parse with the `email` module. For the document
body, prefer the `text/plain` part; when only `text/html` exists, normalize it
with **Docling's HTML backend** rather than the trafilatura web path. Docling
preserves email structure (tables, lists, emphasis) and yields `canonical_json`,
so HTML email bodies get the same structure-aware chunking as documents; the
trafilatura path, built for web articles, discards tables and other "non-article"
structure. (The URL ingestion path keeps trafilatura; only email HTML changes.)
The raw message bytes are kept in `raw_content` for provenance, exactly as files
keep their originals. `content_type` is `message/rfc822`.

### Attachments

PDF and DOCX attachments are ingested as their own documents and linked back to
the email; all other attachment types (images, spreadsheets, archives, etc.) are
skipped. This reuses the existing file path (`acquire`/`normalize` → Docling)
unchanged — the only new work is extracting qualifying attachment parts from the
message and creating the email-to-attachment link. The email body is always
ingested regardless of attachments.

### Metadata captured

Into `source_meta` per message: `from`, `to`, `cc`, `subject`, `date`,
`message-id`, `in-reply-to`, `references`, mailbox/folder, and `stream_id`. The
`in-reply-to`/`references` headers carry thread structure.

### Threading and relationships

`In-Reply-To` and `References` let messages in the same thread link to each
other (a `reply-to` link type), giving the roadmap's thread preservation. As with
every document, shared-entity links via `compute_document_links` already connect
an email to documents and notes on the same subject, so cross-source discovery
(an email referencing a PDF) works without email-specific code.

### Backfill and retention

- **On add:** bounded backfill — the most recent N messages, or messages since a
  cutoff date, rather than the entire mailbox.
- **Retention:** messages are ordinary documents and persist; a pruning policy is
  an open question, not required initially.

### Error handling and backoff

- Distinguish authentication failures from transient ones. A transient network
  error increments `consecutive_failures` and retries on the next cycle. An auth
  failure should disable the stream and surface a clear "re-authenticate" state
  rather than retrying a bad credential repeatedly (which can lock an account).
- A single unparseable message fails only its own ingest; the rest of the batch
  proceeds.

## Surfaces: CLI and MCP

New management commands and tools, mirroring the existing ingest surface.

| Surface | Addition | Purpose |
|---|---|---|
| CLI | `hermione feed add <url>` | Subscribe to an RSS feed, discover title, optional immediate backfill |
| CLI | `hermione feed list` | Show feeds with status, last poll, failure count |
| CLI | `hermione feed remove <id>` | Unsubscribe (decide whether to keep past items) |
| CLI | `hermione feed poll [<id>]` | Force a poll now, for testing without waiting on the scheduler |
| CLI | `hermione mailbox add <host> <user>` | Add an IMAP account; prompts for the password and stores it in the keyring |
| CLI | `hermione mailbox list` / `remove` / `poll` | Manage and force-poll email streams |
| MCP | `add_feed`, `list_feeds`, `remove_feed` | Let an AI client manage RSS subscriptions |
| MCP | `list_mailboxes` (no credential entry) | Let an AI client see email streams; secrets are entered via the CLI, not MCP |

RSS verbs say "feed" and email verbs say "mailbox" because those are the natural
user-facing nouns for each *kind*; both write `streams` rows (`kind = rss` /
`kind = email`) over the same table. Credential entry stays on the CLI, where it
can prompt and write to the keyring directly; the MCP surface never accepts a
password.

Querying needs no new surface: stream items are reachable through the existing
`search`, `answer`, `retrieve_chunks`, and entity/link tools, with
`source_type="rss"` or `source_type="email"` as an optional filter.

## Decision record: task queue

**Decision:** use Procrastinate as the task queue and scheduler for streams (and,
eventually, for all ingestion). This confirms the existing choice in `CLAUDE.md`
rather than changing it.

**Requirements that drove it:** Postgres-backed with no extra infrastructure
(the app is single-user and local-first, already on Postgres + pgvector and
`psycopg` v3); async-native to match the async pipeline; cron-style recurring
scheduling for polling; and queue routing plus per-worker concurrency so cheap
polling can run in parallel while LLM enrichment stays serialized.

**Alternatives considered:**

| Option | Verdict |
|---|---|
| **Procrastinate** (chosen) | Postgres-only, async-native on `psycopg` v3, cron periodic tasks, queue routing, per-worker concurrency. Already integrated. Meets every requirement. |
| **pgqueuer** | The only other serious Postgres-native async option. Leaner, uses `LISTEN/NOTIFY` + `FOR UPDATE SKIP LOCKED`, has built-in scheduling. Younger and less featureful; offers nothing we lack, and switching would cost integration work for no gain. |
| **Celery** | Mature, but needs a Redis/RabbitMQ broker (the database broker is discouraged) and is sync-first. Adds infrastructure against the local-first goal. |
| **Dramatiq / arq / RQ / Taskiq** | All require Redis or RabbitMQ as a broker. Same infrastructure objection; none are Postgres-native. |
| **Custom Postgres queue** | `FOR UPDATE SKIP LOCKED` by hand. Reinvents what Procrastinate already provides; only justified if requirements were trivial, which they aren't. |

The deciding factor is the no-new-infrastructure constraint: it eliminates every
broker-based queue, leaving Procrastinate and pgqueuer, and Procrastinate wins on
maturity and being already wired in. This decision is revisitable if a future
need (e.g. multi-machine processing) outgrows a Postgres-backed queue, but
nothing in the streams milestone does.

## Configuration

A few additions to `Settings`:

- Default poll interval.
- Default backfill count on first add (RSS entries / email messages).
- Failure threshold before auto-disable.
- Per-feed HTTP timeout (can reuse the acquire client settings).
- IMAP defaults: port and TLS on/off, default mailbox (`INBOX`), connection
  timeout. The keyring service-name prefix used to build `secret_ref`.

## Settled decisions

- **Source granularity.** One shared `Source` per stream kind (`rss`, `email`),
  not one per feed/account, so the existing `source_type` filter stays meaningful.
  Per-stream filtering is done through `source_meta.stream_id`.
- **Dedup location.** Stable-id columns (`stream_id`, `external_id`) on
  `documents` with a unique index, not a separate `stream_items` table. Simpler,
  and a single indexed lookup per item. Revisit only if we need to track entries
  we deliberately chose *not* to ingest.
- **Content source (RSS).** When an entry has both a link and inline content,
  prefer the full article fetched from the link (via `acquire_url` + trafilatura),
  falling back to the entry's inline `content`/`summary` when there's no link, the
  fetch fails, or extraction is empty.
- **Retention.** Infinite for now. Stream items are kept indefinitely, like every
  other document. No cap or age-based pruning until volume proves it necessary.
- **Email HTML bodies.** Normalize with Docling's HTML backend, not trafilatura.
  Verified empirically: on a representative email, trafilatura dropped the data
  table, signature, and emphasis, while Docling preserved the table and produced
  `canonical_json` for structure-aware chunking. The URL path keeps trafilatura;
  only email HTML uses Docling.
- **Attachments.** Ingest PDF and DOCX attachments as separate linked documents
  through the existing file path; skip all other types. The email body is always
  ingested regardless.

## Out of scope (deferred to later milestones)

- **Email push (IMAP IDLE).** Near-real-time delivery. Interval polling first;
  revisit once it's proven.
- **Provider APIs / OAuth.** Gmail/Graph and other OAuth-based access. IMAP only
  for now.
- **Worker lifecycle.** How the long-running worker is supervised on a single-user
  machine (manual, launchd/systemd, packaged daemon). Tied to the deferred
  packaging decision in the vision doc; addressed in a later milestone.

## Suggested build order

RSS first, then email on the same machinery:

1. `streams` table (with `config` and `secret_ref`) + `documents` dedup columns
   (migration).
2. RSS acquire adapter (`feedparser` + reuse `acquire_url`) producing
   `AcquiredContent`, wired into `ingest_and_process` with `source = rss`.
3. CLI `feed add` / `list` / `remove` / `poll`, with `poll` driving ingestion
   synchronously for testing.
4. Periodic scheduler task + per-stream poll task in the workers package.
5. Conditional GET, backfill bound, and failure backoff.
6. MCP feed-management tools.

Stages 1–3 give a usable manual "poll this feed now" feature; stages 4–5 make it
autonomous; stage 6 exposes it to AI clients.

Email then reuses stages 1 and 4–5 unchanged and adds:

7. `keyring` integration and `hermione mailbox add` (prompt + store credential).
8. IMAP acquire adapter (`aioimaplib` + stdlib `email`) producing
   `AcquiredContent` with `source = email`; UID/UIDVALIDITY cursor and
   Message-ID dedup.
9. Remaining `mailbox` CLI verbs and the `list_mailboxes` MCP tool.

Calendar, the third stream type, reuses the same stages with its own acquire
adapter.

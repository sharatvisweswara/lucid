# Personal streams

Milestone 3 expands the corpus from one-shot items (a URL, a file, a note you
hand the system once) into ongoing sources that keep producing new items over
time: RSS feeds, email, and calendar. This document describes the general model
those sources share, then the specifics of the first one, RSS feed ingestion.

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
| `title` | Human label, often discovered from the feed |
| `enabled` | Whether the scheduler should poll it |
| `interval` | Desired poll cadence (or a global default) |
| `cursor` (JSONB) | Incremental-fetch state: ETag, Last-Modified, last-seen timestamp, sync token |
| `last_polled_at`, `last_success_at` | Observability |
| `consecutive_failures`, `last_error` | Backoff and surfacing broken feeds |
| `created_at` | Provenance |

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

## Surfaces: CLI and MCP

New management commands and tools, mirroring the existing ingest surface.

| Surface | Addition | Purpose |
|---|---|---|
| CLI | `hermione feed add <url>` | Subscribe, discover title, optional immediate backfill |
| CLI | `hermione feed list` | Show feeds with status, last poll, failure count |
| CLI | `hermione feed remove <id>` | Unsubscribe (decide whether to keep past items) |
| CLI | `hermione feed poll [<id>]` | Force a poll now, for testing without waiting on the scheduler |
| MCP | `add_feed`, `list_feeds`, `remove_feed` | Let an AI client manage subscriptions |

These verbs say "feed" because they manage the RSS *kind* of stream, where that's
the natural user-facing noun; they write `streams` rows with `kind = rss`. Later
stream kinds get their own verbs (e.g. an email mailbox) over the same table.

Querying needs no new surface: feed items are reachable through the existing
`search`, `answer`, `retrieve_chunks`, and entity/link tools, with
`source_type="rss"` as an optional filter.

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
- Default backfill count on first add.
- Failure threshold before auto-disable.
- Per-feed HTTP timeout (can reuse the acquire client settings).

## Open questions to settle before building

- **Source granularity.** One shared `Source` named `rss` (so `source_type="rss"`
  filters all feeds) versus one `Source` per feed (finer filtering, more rows).
  Recommendation: a single `rss` source, with per-stream filtering done through
  `source_meta.stream_id`, to keep the existing source-type filter meaningful.
- **Dedup location.** Columns on `documents` (proposed) versus a dedicated
  `stream_items` table. Columns are simpler and sufficient unless we later need to
  track entries we chose *not* to ingest.
- **Full-article vs inline content** as the default when both exist (proposed:
  prefer full article, fall back to inline).
- **Retention.** Whether high-volume feeds need a cap or age-based pruning.
- **Worker lifecycle.** Streams assume a long-running worker. How that process is
  supervised on a single-user machine (manual, launchd/systemd, packaged daemon)
  ties into the deferred packaging decision in the vision doc.

## Suggested build order

1. `streams` table + `documents` dedup columns (migration).
2. RSS acquire adapter (`feedparser` + reuse `acquire_url`) producing
   `AcquiredContent`, wired into `ingest_and_process` with `source = rss`.
3. CLI `feed add` / `list` / `remove` / `poll`, with `poll` driving ingestion
   synchronously for testing.
4. Periodic scheduler task + per-feed poll task in the workers package.
5. Conditional GET, backfill bound, and failure backoff.
6. MCP feed-management tools.

Stages 1–3 give a usable manual "poll this feed now" feature; stages 4–5 make it
autonomous; stage 6 exposes it to AI clients. Email and calendar reuse stages 1
and 4–5 unchanged, supplying their own acquire adapters in place of stage 2.
</content>
</invoke>

# Rust-Native Stack Investigation

As of June 15, 2026, this note captures the current feasibility of moving
Hermione toward a fully self-contained native app:

- frontend packaged in Tauri
- backend rewritten in Rust
- current Python-only seams replaced where practical
- Procrastinate replaced with a Rust-native job system

This is a research memo, not a committed implementation plan.

## Current Hermione seams that matter

The existing code already gives us one clean boundary that makes a gradual
rewrite possible:

- The web UI talks to a typed `DataClient` interface and does not fetch
  directly: `web/src/data/client.ts`.
- The FastAPI layer is intentionally thin and mounts everything under `/api`:
  `src/hermione/api/app.py`.
- The web UI architecture explicitly anticipated a later native shell:
  `docs/architecture/web-ui.md`.

The backend is not just CRUD. The hard parts today are:

- document normalization and conversion: `src/hermione/ingest/normalize.py`
- structure-aware chunking: `src/hermione/ingest/chunk.py`
- hybrid retrieval and reranking: `src/hermione/query/service.py`
- background jobs and scheduling: `src/hermione/workers/`

## Finding 1: Tauri packaging is feasible now

Packaging the current frontend in Tauri is low risk.

Why:

- The UI is already decoupled from the backend through `DataClient`.
- The backend already knows how to serve built static assets from `web/dist/`
  in packaged mode.
- The frontend HTTP client already supports a configurable API base URL in
  `web/src/data/http/client.ts`.

Practical implication:

- Hermione can become a self-contained native app before the backend rewrite is
  complete.
- The simplest path is Tauri shell + bundled frontend + a local backend process
  on loopback.
- That path preserves the current `/api` contract and avoids a risky rewrite of
  frontend data flow.

Relevant sources:

- local: `docs/architecture/web-ui.md`
- local: `src/hermione/api/app.py`
- local: `web/src/data/client.ts`
- local: `web/src/data/http/client.ts`
- Tauri docs: <https://tauri.app/start/>
- Tauri sidecars: <https://tauri.app/develop/sidecar/>
- Tauri resources: <https://tauri.app/develop/resources/>
- Tauri localhost plugin: <https://tauri.app/plugin/localhost/>

## Finding 2: A Rust backend rewrite is feasible in layers

The Rust rewrite is feasible if it is staged. It is not a good big-bang
candidate.

Good early Rust targets:

- API server
- config/runtime/bootstrap
- query service
- stream polling and worker runtime
- chat persistence and job orchestration
- Postgres access layer

Hard late target:

- Docling-backed normalization and chunking

Why:

- The API and UI seam is already clean.
- The schema is ordinary Postgres plus `pgvector`, `JSONB`, and indexes; this
  is straightforward to port to Rust with `sqlx` or similar.
- The ingest pipeline depends on Python-native libraries for its highest-value
  behavior, especially Docling and trafilatura.

Practical implication:

- Rewrite the service/runtime layers first.
- Treat document conversion as its own problem, not as a side effect of the API
  rewrite.

## Finding 3: Docling currently does two distinct jobs for Hermione

Docling is not just a parser here. It provides two separate capabilities:

1. conversion into Markdown plus a structured document representation
2. structure-aware chunking with section/page/type metadata

Current integration points:

- conversion and canonical JSON:
  `src/hermione/ingest/normalize.py`
- structure-aware chunking:
  `src/hermione/ingest/chunk.py`

Hermione currently expects, directly or indirectly:

- Markdown output
- a structured document object that can be serialized and later reconstructed
- section-path information
- chunk type labels
- page provenance

That combination is the real replacement target.

## Finding 4: There is no clean Rust-native Docling equivalent today

There is no single mature Rust crate that clearly replaces the full Hermione
Docling seam:

- PDF, DOCX, XLSX, text, and HTML conversion
- Markdown rendering
- structured canonical document model
- structure-aware chunking
- page and block provenance

Rust has useful building blocks, but not one unified replacement.

Useful lower-level crates:

- `calamine` for spreadsheet reading:
  <https://docs.rs/calamine/latest/calamine/>
- `docx-rs` for DOCX parsing:
  <https://docs.rs/docx-rs/latest/docx_rs/>
- `html2md` for HTML to Markdown:
  <https://docs.rs/html2md/latest/html2md/>
- `lopdf` and `pdf-extract` for pure-Rust PDF text extraction:
  <https://docs.rs/lopdf/latest/lopdf/>
  <https://docs.rs/pdf-extract/latest/pdf_extract/>

These are components, not a Docling substitute.

## Finding 5: `kreuzberg` is the strongest serious replacement candidate

`kreuzberg-dev/kreuzberg` is the only investigated Rust-first project that
looks plausibly close to Hermione's current needs.

What its own repo claims:

- Rust core
- 96 file formats
- Markdown/HTML/plain rendering
- OCR support
- table extraction
- REST API / CLI / MCP server modes
- chunking and structured extraction features

Relevant repo details:

- 8.5k GitHub stars and 5,994 commits as of June 15, 2026
- extensive polyglot bindings
- explicit support for PDF, Office documents, HTML, images, and archives

Useful excerpts:

- repo overview and scale:
  <https://github.com/kreuzberg-dev/kreuzberg>
- docs:
  <https://docs.kreuzberg.dev/>

What makes it promising:

- It is actually Rust-native.
- It spans the same broad input family Hermione cares about.
- It already thinks in terms of extraction results and chunking rather than
  simple text scraping.

What remains unproven for Hermione:

- whether its structured output cleanly maps to Hermione's exact metadata needs
- whether chunk boundaries are deterministic enough for reprocessing
- whether section/page/type metadata are available with the consistency Hermione
  gets from Docling's current path
- whether its output quality on complex PDFs matches Docling closely enough

Conclusion:

- `kreuzberg` is worth a real spike.
- It is not yet proven as a drop-in Docling replacement for Hermione.

## Finding 6: `transmutation` is narrower and not a full replacement

`hivellm/transmutation` is better understood as a lightweight Rust conversion
layer than a true Docling replacement.

What its own repo states:

- pure Rust implementation
- powered by `lopdf` for PDF and `docx-rs` for DOCX
- inspired by Docling
- status `v0.3.0`

The repo also makes clear that it is built to be faster and lighter, not to
provide full document understanding parity with Docling.

Relevant repo:

- <https://github.com/hivellm/transmutation>

Why it falls short for Hermione:

- no clear evidence of a Docling-like canonical document model
- no clear evidence of strong structure-aware chunk metadata
- likely suitable for fast Markdown/text conversion, not for reproducing the
  current `canonical_json + chunk_document(...)` behavior

Conclusion:

- `transmutation` is a plausible utility component.
- It is not a convincing primary replacement for the Hermione Docling seam.

## Finding 7: The best Rust-native replacement for Procrastinate is Fang

For Hermione's current worker model, `fang` is the closest semantic match to
Procrastinate.

### What Hermione needs from Procrastinate today

Current behavior in the codebase:

- Postgres-backed durable jobs:
  `src/hermione/workers/__init__.py`
- named queues such as `poll`, `ingest`, and `intelligence`:
  `src/hermione/workers/pipeline.py`,
  `src/hermione/workers/streams.py`,
  `src/hermione/workers/intelligence.py`
- periodic cron scheduling:
  `scheduler_tick` in `src/hermione/workers/streams.py`
- duplicate suppression through queueing locks:
  `src/hermione/workers/streams.py`
- schema bootstrap outside Alembic:
  `ensure_procrastinate_schema` in `src/hermione/launcher.py`

The required feature set is therefore:

- durable DB-backed jobs
- delayed jobs / scheduled execution
- periodic cron-style jobs
- retries / backoff
- per-job-type or per-queue worker routing
- uniqueness / duplicate suppression

### Candidate comparison

#### 1. Fang

Docs and repo:

- docs.rs: <https://docs.rs/fang/latest/fang/>
- repo: <https://github.com/ayrat555/fang>

What Fang explicitly provides:

- Postgres-backed queueing
- scheduled jobs
- cron jobs
- unique tasks
- retries with configurable backoff
- workers that can execute only specific task types

Useful repo facts as of June 15, 2026:

- 716 GitHub stars
- 144 commits
- current docs.rs stable line: `0.10.4`
- repo README already documents `0.11.0-rc1`

Why Fang fits Hermione best:

- cron jobs map directly to `scheduler_tick`
- unique tasks map closely to current queueing-lock behavior
- task types map well to Hermione's current queue partitioning
- it keeps the operational model simple: DB-backed workers with explicit task
  structs and retries

Main downside:

- less general and less composable than Apalis
- less transaction-heavy and lower-level than `sqlxmq`

### 2. sqlxmq

Docs and repo:

- docs.rs: <https://docs.rs/sqlxmq/latest/sqlxmq/>
- repo: <https://github.com/Diggsey/sqlxmq>

What `sqlxmq` explicitly provides:

- PostgreSQL-only queue
- delayed jobs
- reliable delivery
- retries with exponential backoff
- transactional enqueue and completion
- checkpointing
- `NOTIFY`-based polling
- concurrency controls

Useful repo facts as of June 15, 2026:

- 159 GitHub stars
- 54 commits

Why `sqlxmq` is attractive:

- strongest Postgres semantics of the candidates
- very good fit if transactional enqueue/completion is a priority
- good low-level foundation for a serious Rust backend

Why it is not the best direct Procrastinate replacement:

- no first-class cron/periodic scheduling story comparable to Fang's docs
- no obvious built-in unique-task API matching Hermione's current duplicate
  suppression ergonomics
- would likely require a custom scheduler layer and custom dedupe policy

Conclusion:

- `sqlxmq` is the best low-level Postgres queue foundation.
- It is not the best drop-in replacement for Hermione's current worker model.

### 3. Apalis + apalis-postgres

Docs and repo:

- core docs.rs: <https://docs.rs/apalis/latest/apalis/>
- postgres docs.rs: <https://docs.rs/apalis-postgres/latest/apalis_postgres/>
- repo: <https://github.com/apalis-dev/apalis>

What it explicitly provides:

- general background processing framework
- Postgres storage using `NOTIFY` and `SKIP LOCKED`
- retries, timeouts, rate limits, middleware, observability
- worker concurrency and multiple storage backends
- heartbeat and orphaned-job re-enqueueing

Useful repo facts as of June 15, 2026:

- 1.2k GitHub stars
- 657 commits
- latest repo release visible on GitHub: `v0.7.4`, November 18, 2025
- current crate line is in `1.0.0-rc.x`

Why Apalis is interesting:

- probably the broadest and most active ecosystem
- strong for complex worker pipelines
- useful if Hermione later wants richer middleware or workflows

Why it is not the cleanest replacement here:

- it is more of a general job-processing framework than a direct Procrastinate
  substitute
- the ergonomic fit for Hermione's current cron + dedupe + typed queue model is
  less obvious than Fang's
- the current `1.0.0-rc` state adds some churn risk

Conclusion:

- Apalis is credible.
- It is a heavier conceptual shift than Fang for Hermione.

### 4. Rexecutor

Docs and repo:

- docs.rs: <https://docs.rs/rexecutor/latest/rexecutor/>
- repo: <https://github.com/Johnabell/rexecutor>

What it explicitly provides:

- cron executors
- unique jobs
- pruning
- executor-specific worker selection

Why it is not the recommendation:

- docs.rs version is only `0.1.0`
- tiny public adoption footprint
- repo is much smaller and earlier than the other candidates

Conclusion:

- promising ideas
- too early for Hermione to standardize on

## Queue recommendation

If the goal is "replace Procrastinate in Rust with the least conceptual churn,"
use **Fang**.

Why:

- it matches Hermione's current needs directly
- cron scheduling is first-class
- unique tasks cover the current queueing-lock pattern
- retries and task-type-specific workers are already built in
- it preserves the simple mental model of "enqueue typed work into the DB and
  run dedicated workers"

If the goal later shifts to "build the most Postgres-native and transactional
queue runtime possible," re-evaluate **sqlxmq**.

Short version:

- best direct replacement for Procrastinate: **Fang**
- best lower-level Postgres queue foundation: **sqlxmq**
- best broad job-processing framework: **Apalis**

## Recommended migration order

1. Keep the frontend as-is and package it in Tauri.
2. Rewrite the API/query/runtime layers in Rust.
3. Replace Procrastinate with Fang.
4. Spike Kreuzberg against Hermione's exact normalize/chunk metadata contract.
5. Keep a small Python conversion sidecar only if the Rust document stack still
   fails parity on PDFs.

## One-sentence conclusion

Hermione can become a native Rust/Tauri app incrementally, but the hard problem
is not the web shell or the queue layer; it is reproducing Docling-quality
document structure and chunk metadata in a Rust-native stack.

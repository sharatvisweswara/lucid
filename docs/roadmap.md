# Roadmap

Last PM review: 2026-08-16
Recent history audit: last 100 commits through `edecec1`

## Product Management Operating Model

This roadmap is the product source of truth. Keep it focused on user-visible
outcomes, milestone sequencing, and priority tradeoffs; keep detailed build
plans in `docs/plans/`; move completed plans to `docs/history/` once their
roadmap items are shipped and verified.

The maintenance process is documented in `docs/guides/roadmap-management.md`.

### Current Focus

Active product focus: **Milestone 5: Usability & Quality of Life**.

The core corpus, relationship layer, API, and web UI are already usable. The
last 100 commits shifted the project from "build the main surfaces" to "make the
daily workflow reliable, complete selective email capture, and sequence the
remaining stream/platform work."

Current execution candidates:

- **Library quality:** SHA-28 entity merge/alias is shipped and verified on
  `origin/main` through `edecec1`; migration normalization, service/API
  contracts, CLI/MCP, Entity Detail UI, and real-stack E2E coverage are complete.
  The completed plan is now in `docs/history/entity-merge-alias.md`.
- **Personal Streams:** SHA-33 selective email capture is shipped and verified;
  richer source metadata and broader cross-source relationships remain current
  stream gaps. Calendar ingestion is deliberately deferred pending a future
  private-provider authentication decision; see `docs/plans/calendar-integration.md`.
- **Intelligence ergonomics:** the synthesized report view is deferred until
  Hermione has a sufficiently varied corpus for meaningful validation and a
  stronger-than-local model is available for report quality. Revisit after the
  Personal Streams work and record the model/corpus prerequisites before
  implementation.

Strategic next platform focus: **Milestone 3: Personal Streams**.

RSS and IMAP email ingestion are implemented. Recent history also shows the
mutable-item ledger, content-hash gating, encrypted connector secrets,
GitHub/Jira polling adapters, GitHub/Jira cross-source reference extraction, and
SHA-33 selective email capture implemented with tests. The reference extractor
shipped in `7526d4a` and creates idempotent `references` links for resolved
Jira-key and GitHub-reference matches. Calendar ingestion, broader
source-specific metadata preservation, and Slack remain open. Relevant docs:

- `docs/plans/dev-streams.md`
- `docs/history/dev-streams-implementation.md`
- `docs/plans/stream-triage.md`
- `docs/history/selective-email-capture.md`
- `specs/personal-streams/STATUS.md`
- `specs/email-readable-body/STATUS.md`

### Execution Plan Index

Use this index during roadmap review to decide whether an item is ready for
implementation, still needs product shaping, or should be retired.

| Plan | Roadmap Area | Status |
|---|---|---|
| `docs/plans/agentic-chat-agno.md` | Milestone 5 / Intelligence | Durable agentic chat and streaming UI shipped; chat-specific model overrides now fall back cleanly to shared LLM settings. Remaining follow-ups are local Ollama smoke coverage and background-job strategy. |
| `docs/plans/intelligence-page.md` | Milestone 5 / Intelligence | History rail, richer cards, scoped queries, resume/re-run, and copy-with-citations shipped. Synthesized report is deferred pending corpus and model prerequisites. |
| `docs/history/inbox-bulk-actions.md` | Milestone 5 / Inbox & triage | Shipped and verified: `x` marking, Shift-click visible-range selection, atomic bulk archive/restore, batch undo, and deterministic inbox triage e2e coverage. |
| `docs/history/e2e-integration-test.md` | Milestone 5 / Quality | Inbox bulk triage, failed-document recovery, quarantine review, RSS ingestion, and citation jump are covered end to end. |
| `docs/history/command-center.md` | Milestone 4 / Command Center | Implemented in web UI and covered by e2e ingestion flow. Its scope is ingestion entry, not the independently shipped command-palette verbs. |
| `docs/history/full-themeability-plan.md` | Milestone 5 / UX polish | Implemented with named theme registry, runtime, Settings picker, tests, and `docs/guides/theme-development.md`. |
| `docs/history/entity-merge-alias.md` | Milestone 5 / Library & entities | Shipped and verified on `origin/main` through `edecec1`: migration normalization, canonical resolution, merge/alias service and API contracts, CLI/MCP curation, Entity Detail management UI, and real-stack E2E coverage. |
| `docs/history/selective-email-capture.md` | Milestone 3 / Personal Streams | Shipped and verified on `origin/main` through `5aec5ff`: Starred / Flagged default, explicit Capture all opt-in, safe status/settings controls, deterministic backend coverage, and real-stack API/worker/web/Playwright coverage. Richer capture rules remain deferred. |
| `docs/plans/calendar-integration.md` | Milestone 3 / Personal Streams | Deferred by product decision (2026-08-17). ICS-first planning and a provider assessment are complete; do not implement until the iCloud public-link versus authenticated CalDAV/Google OAuth decision is reopened. |
| `docs/plans/dev-streams.md` | Milestone 3 / Personal Streams | GitHub/Jira mutable-item model and cross-source reference extraction shipped; broader developer-source scope remains deferred. |
| `docs/history/dev-streams-implementation.md` | Milestone 3 / Personal Streams | Completed as-built record for stages 1-5, including `7526d4a` cross-reference links. |
| `docs/plans/stream-triage.md` | Milestone 3 / Personal Streams | Core ledger/quarantine/admit/reject flow and deterministic review e2e coverage shipped; feedback learning remains deferred. |
| `docs/history/docling-integration.md` | Milestone 1 / Core Corpus | Shipped in `33217d8`: Docling canonical JSON, derived markdown, and structure-aware chunking. |
| `docs/history/multi-instance-launcher.md` | Developer experience | Superseded by the current Docker/Tauri/backend-frontend runtime direction; retained for context. |
| `docs/future/web-prototype-gap-remediation.md` | Web UI polish | Parked; requires a fresh visual audit before any prototype-parity work is reactivated. |

## Milestone 0: Foundation ✓

Get the core infrastructure working end-to-end with no real features yet.

- [x] Database schema for knowledge objects, chunks, and embeddings
- [x] Alembic migrations wired up and running against Postgres + pgvector
- [x] Background worker infrastructure (framework choice, job dispatch)
- [x] Basic CLI skeleton with subcommands
- [x] MCP server skeleton that starts and responds to tool listings
- [x] Configuration and logging

## Milestone 1: Core Corpus ✓

Ingest content, generate summaries, and query it back.

- [x] Ingest pipeline for URLs, PDFs, markdown, DOCX, plain text, and short notes
- [x] Content normalization to canonical markdown representation
- [x] Chunking and embedding generation
- [x] Summary and key takeaway generation per item
- [x] Hybrid retrieval: vector search + full-text search + metadata filtering
- [x] Reranking over retrieved candidates
- [x] MCP tools for ingestion and querying
- [x] CLI commands for ingestion and querying

## Milestone 2: GraphRAG-lite ✓

Connect ideas across documents with entities and typed relationships.

- [x] Entity extraction (people, organizations, projects, topics, etc.)
- [x] Typed relationship extraction (supports, contradicts, references, same-topic)
- [x] Entity and relationship storage in Postgres
- [x] Relationship-aware query expansion during retrieval
- [x] MCP tools for entity traversal and relationship queries
- [x] CLI commands for exploring entities and connections

## Milestone 3: Personal Streams

Expand the corpus beyond documents into ongoing activity.

- [x] RSS feed ingestion with polling
- [x] Email ingestion via IMAP polling and local EML import
- [x] Email readable-body cleanup before enrichment
- [x] Email attachment ingestion for PDF/DOC/DOCX with parent links
- Calendar event ingestion — deferred pending a private-provider authentication
  decision; the shaped ICS/CalDAV tradeoffs are in
  `docs/plans/calendar-integration.md`
- [x] Mutable-item support: re-ingest items that change after first ingestion, gated by content hash (see `docs/plans/dev-streams.md`)
- [x] GitHub PR ingestion as mutable items
- [x] Jira issue ingestion as mutable items
- [x] Secret-backed connector setup for email, GitHub, and Jira
- [x] Stream item triage: admission control, quarantine, rejection, and stream-specific labeling (see `docs/plans/stream-triage.md`)
- Source-specific metadata preservation beyond current stream metadata, especially calendar-specific attendees and event fields
- Cross-source relationship discovery beyond the shipped GitHub PR ↔ Jira ticket
  reference extraction (e.g., an email references a document discussed in a
  meeting)
- [x] Selective email capture by user signal: Starred / Flagged is the default
  for new and existing email streams without `email_capture`; Capture all is an
  explicit opt-in. The shipped v1 records skipped/pending/indexed states,
  rechecks the standard IMAP `\Flagged` signal with bounded metadata work, and
  preserves indexed documents when a flag is removed. Deterministic backend
  integration and real-stack API/worker/web/Playwright coverage are included;
  richer rules such as labels, folders, colors, keywords, Boolean combinations,
  and provider-specific APIs remain deferred. See
  `docs/history/selective-email-capture.md`.
- Aspirational: Slack ingestion, gated on triage being proven on lower-noise sources

## Milestone 4: Exploration UX

Purpose-built interface for navigating and discovering knowledge.

- [x] UI approach decided: local web app served by the backend (native deferred)
- [x] FastAPI HTTP API (`src/hermione/api/`) wrapping the service functions
- [x] React web app: inbox-first three-pane shell, item detail, Ask, Library, entity pages
- [x] Search and filter UI beyond what MCP clients provide
- [x] Command Center drawer for note, URL, file, and stream setup entry
- [x] Named theme system with Settings picker and theme-development guide
- [x] Local desktop shell work completed through Tauri sidecar prototype; current runtime direction later split backend and frontend again
- Graph visualization for entities and relationships (entity pages exist; force-directed view pending)
- Timeline views across source types
- Collection and workspace management
- [x] Handled-state via binary archive state so the inbox can reach empty

The web UI and API design is documented in `docs/architecture/web-ui.md`; the route
reference and run instructions in `docs/guides/api.md`.

## Milestone 5: Usability & Quality of Life

Improvements to the existing surfaces — no new source integrations. Each item is
tagged with a priority: **[P0]** highest daily-use payoff for the surface area,
**[P1]** worth doing soon, **[P2]** nice once the corpus grows or time allows.

Shipped quality baseline:

- [x] Deterministic end-to-end product harness via `task e2e` covering the real
  API, worker, web app, and browser with local fixtures, fake OpenAI-compatible
  AI responses, a disposable `hermione_e2e` database, saved screenshots in
  `.e2e-artifacts/`, and seeded quarantine coverage.

All current P0 workflow and trust-loop items are shipped and verified. The
remaining e2e backlog is P1/P2 regression coverage.

Product note: read/unread status is deliberately excluded. This is an information
stream, not an email client — an item is either done with (archived) or not. Any
"handled" state stays binary.

### Inbox & triage

- [x] **[P0] Bulk actions on multi-select.** Inbox and Archive now support
  `x` marking, Shift-click visible-range selection, atomic bulk archive/restore,
  and a batch-level undo. Re-triage remains separately scoped until its user
  action and server semantics are defined; see
  `docs/history/inbox-bulk-actions.md`.
- [x] **[P0] Undo toast for archive/reject.** Archive/reject undo shipped via `UndoToast`; keep e2e coverage as a separate backlog item.
- **[P2] Snooze / remind-later.** Disposition exists (`pending`/`admitted`/`rejected`) but nothing defers. Let an item drop out of the inbox until a chosen time, then resurface at top. Pairs with the `needs-reply` triage label; intentionally deferred behind entity quality and Personal Streams work.
- [x] **[P1] Saved filter combos.** Inbox and Archive filter combinations can
  be named, persisted locally, restored from the left rail, renamed, and
  deleted; invalid stored data and unavailable streams degrade safely.
- [x] **[P1] Explain a triage label.** Inbox items expose an accessible
  explanation with labels, classifier score, and matched rule; missing
  classifier rationale is reported explicitly rather than guessed.

### Reading & detail pane

- [x] **[P0] Citation jump.** Ask/chat citations now open the document and highlight the cited chunk.
- [x] **[P1] In-document find.** Reader-local find now searches normalized content with match navigation and active-match highlighting; citation jump remains supported.
- **[P2] Reader font/width/density controls.** Extend the existing theme system in Settings with reading-pane width and font-size toggles for long `normalized_content`.

### Intelligence (ask / search / chat)

- [x] **[P0] Scoped queries.** Ask/Search can be constrained to the current
  stream, an entity, or active `LibraryFilters` (including date range); scope
  is visible, persisted with the session, and applied by retrieval. Saved
  filters remain separately scoped. "Ask, but only over this entity's docs."
- [x] **[P1] Recent Intelligence history rail.** Ask/search sessions and chat conversations are persisted and shown in recent history.
- [x] **[P1] Resume / re-run a recent session.** Recent Ask/Search entries now
  offer one-click "Ask again" and "Continue as chat" actions with busy and
  failure feedback.
- [x] **[P1] Copy answer with citations as markdown.** Ask answers can be copied as Markdown with a linked source list; empty answers omit the action and clipboard failures are actionable.
- [x] **[P1] Richer search result cards.** Score badges, latency, metadata, and pagination shipped from `docs/plans/intelligence-page.md`.
- **[P2] Synthesized report view.** Long-form structured synthesis remains from `docs/plans/intelligence-page.md`.

### Library & entities

- [x] **[P0] Failed-document reprocess.** Failed documents can be reprocessed from Library/Settings/detail surfaces.
- **[P1] Entity merge / alias.** Extraction produces duplicates ("OpenAI" vs "Open AI"). A merge action that re-points `EntityDocument` mentions, or even a manual "these are the same," gets valuable as the corpus grows.
- [x] **[P1] Column sort + density toggle on Library.** Library sorting by
  `created_at`, `updated_at`, or source now uses stable server-side pagination,
  URL-backed direction controls, and a locally persisted compact row mode.

### Cross-cutting

- [x] **[P0] Command palette with verbs.** `CommandPalette` now runs archive for an eligible selected inbox item, reprocess for a failed selected document, ask about the selected content, and opens the Theme settings tab. Ineligible contextual actions are absent and archive is disabled while pending.
- [x] **[P1] Live keyboard-shortcut overlay.** `KeyboardHelp` and shared shortcut registry now exist.
- [x] **[P1] Processing visibility.** Settings exposes the processing queue and retry path; a top-bar count remains optional polish.
- [x] **[P2] First-run onboarding.** Backend onboarding exists for connecting the web UI to an API endpoint.

### E2E coverage backlog

These are product-critical flows that should be rolled into `task e2e` as the
features stabilize.

- [x] **[P0] Inbox triage loop.** Deterministic seeded coverage now proves
  inspect → multi-select → archive → undo/restore against the real API, worker,
  and web UI.
- [x] **[P0] Failure + reprocess path.** Deterministic e2e coverage seeds
  recoverable and terminal failed documents, proves the visible error and retry
  action, verifies the real worker reaches `ready`, and keeps a terminal retry
  failure visibly actionable without external services.
- [x] **[P0] Quarantine review action.** Deterministic e2e coverage now seeds
  distinct review rows, verifies their visible detail, admits one through the
  UI into the document/inbox/library surfaces, and proves reject plus undo
  against the real API.
- [x] **[P1] Stream ingestion.** Deterministic local RSS fixture coverage now
  proves stream creation, polling/admission, ready-state processing, and the
  resulting visible Library item through the real API, worker, and browser.
- [x] **[P1] Selective email capture.** Deterministic backend coverage proves
  metadata-only discovery, later `\Flagged` admission, retry/fairness, and
  identity behavior against a real test database with a stateful fake IMAP
  connection; the real-stack run covers setup, safe status, edit flow, and
  backlog confirmation through the API, worker, web app, and Playwright.
- **[P1] Graph visualization.** When the force-directed graph ships, add a real
  assertion there instead of only the entities/graph alias page.
- [x] **[P1] Citation jump.** Deterministic browser coverage now proves an Ask
  citation opens the intended document and flashes the cited passage.
- [x] **[P2] Theme/settings persistence.** Deterministic browser coverage now
  verifies a non-default theme, backend endpoint, and persisted stream setting
  survive reload, with mutated backend state restored after the test.

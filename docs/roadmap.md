# Roadmap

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

- RSS feed ingestion with polling
- Email ingestion
- Calendar event ingestion
- Mutable-item support: re-ingest items that change after first ingestion, gated by content hash (see `plans/dev-streams.md`)
- GitHub ingestion (issues, PRs, reviews, releases) as mutable items
- Jira ingestion (issues, comments, status changes) as mutable items
- Source-specific metadata preservation (threads, senders, attendees, dates)
- Cross-source relationship discovery (e.g., email references a document discussed in a meeting; GitHub PR ↔ Jira ticket reference links)
- Stream item triage: admission control and stream-specific labeling (see `plans/stream-triage.md`)
- Selective email capture by user signal (label/star/folder): for capture-mode email streams, ingest only messages the user marks important in their own mail client rather than the whole mailbox. Requires re-evaluating items already seen and discarded — if a message was polled, judged unimportant, and skipped, later starring it must trigger ingestion this time. That breaks the current insert-or-skip dedup assumption (a seen `external_id` is permanently skipped), so the ledger must distinguish "skipped, may return" from "done," and a changed importance signal must re-open admission. Related to the mutable-item model in `plans/dev-streams.md`, but the trigger is a metadata/importance change, not a content change. Independent of the inbox-mode/archive work.
- Aspirational: Slack ingestion, gated on triage being proven on lower-noise sources

## Milestone 4: Exploration UX

Purpose-built interface for navigating and discovering knowledge.

- [x] UI approach decided: local web app served by the backend (native deferred)
- [x] FastAPI HTTP API (`src/hermione/api/`) wrapping the service functions
- [x] React web app: inbox-first three-pane shell, item detail, Ask, Library, entity pages
- [x] Search and filter UI beyond what MCP clients provide
- Graph visualization for entities and relationships (entity pages exist; force-directed view pending)
- Timeline views across source types
- Collection and workspace management
- Handled-state (archive / read / unread) so the inbox can reach empty — needs a `documents` column + migration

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

Product note: read/unread status is deliberately excluded. This is an information
stream, not an email client — an item is either done with (archived) or not. Any
"handled" state stays binary.

### Inbox & triage

- **[P0] Bulk actions on multi-select.** `useSelection` tracks a single `selectedId`. Add shift-click and an `x` keybinding to mark a range, then archive or re-triage the whole set at once. Single-item triage doesn't scale to inbox-zero.
- **[P0] Undo toast for archive/reject.** Archiving advances selection immediately (`selectAdjacentId`) with no recovery. A short "Archived — Undo" toast plus a `u` keybinding removes the risk of fast keyboard triage.
- **[P1] Snooze / remind-later.** Disposition exists (`pending`/`admitted`/`rejected`) but nothing defers. Let an item drop out of the inbox until a chosen time, then resurface at top. Pairs with the `needs-reply` triage label.
- **[P1] Saved filter combos.** Triage tab + stream filter + segment already live in URL search params. Let the user name and pin a combination (e.g. "Urgent · email stream") to the left rail instead of re-clicking three controls.
- **[P1] Explain a triage label.** `classifier_score` and `triage_labels` are on every item but invisible. A hover/`?` popover showing why something was tagged (score + matched rule) builds trust and speeds quarantine review.

### Reading & detail pane

- **[P0] In-document find and citation jump.** When chat/ask returns a `CitedChunk`, clicking it should open the document scrolled to and highlighting that chunk, not just the top. Chunk `section_path`/`page` metadata already exists to anchor this.
- **[P2] Reader font/width/density controls.** Extend the existing theme system in Settings with reading-pane width and font-size toggles for long `normalized_content`.

### Intelligence (ask / search / chat)

- **[P0] Scoped queries.** Constrain ask/search to the current stream, an entity, or a saved filter. The `LibraryFilters` shape (entity, stream_id, date range) already expresses these scopes. "Ask, but only over this entity's docs."
- **[P1] Resume / re-run a recent session.** `RecentIntelligenceItem` is already stored. Add one-click "ask again" and "continue as chat" so a search can graduate into a conversation without retyping.
- **[P1] Copy answer with citations as markdown.** One button exporting the answer plus its citation list as linked markdown — the most common thing to do with a good answer.

### Library & entities

- **[P0] Failed-document reprocess.** `Document.error_message` exists but there's no surfaced retry. A "reprocess" action on failed docs (and quarantine items) closes the loop without dropping to the CLI.
- **[P1] Entity merge / alias.** Extraction produces duplicates ("OpenAI" vs "Open AI"). A merge action that re-points `EntityDocument` mentions, or even a manual "these are the same," gets valuable as the corpus grows.
- **[P1] Column sort + density toggle on Library.** Sort by `created_at`/`updated_at`/source, plus a compact row mode for scanning hundreds of docs.

### Cross-cutting

- **[P0] Command palette with verbs.** Extend `CommandPalette` from page navigation to running actions — "archive selected", "reprocess", "ask about X", "open theme settings". One keyboard surface for everything.
- **[P1] Live keyboard-shortcut overlay.** `KeyboardHelp` exists; make `?` open a complete cheat sheet generated from the same keymap `useKeyboardNav` uses, so docs can't drift from behavior.
- **[P1] Processing visibility.** A `processing` router and `streams` SSE exist, but the inbox doesn't show in-flight work. A subtle top-bar indicator with counts ("3 enriching") reassures that pending items are moving.
- **[P2] First-run onboarding.** The "No streams configured yet" empty state is the only guidance. A short checklist (add a source → wait for processing → try a question) orients a new corpus.

### E2E coverage backlog

These are product-critical flows that should be rolled into `task e2e` as the
features stabilize.

- **[P0] Inbox triage loop.** Cover seeded inbox items through select → inspect
  → archive, because inbox-zero is the core daily workflow.
- **[P0] Failure + reprocess path.** Seed or induce one failed document, verify
  the error state is visible, then recover it through `REPROCESS`.
- **[P0] Quarantine review action.** The harness already proves page coverage
  with a seeded quarantine row; extend it to verify the actual review/disposition
  path once that action model is settled.
- **[P1] Stream ingestion.** Add at least one real RSS or email fixture once the
  stream model is stable, so polling/admission/ready-state are covered end to
  end instead of only manual ingestion.
- **[P1] Graph visualization.** When the force-directed graph ships, add a real
  assertion there instead of only the entities/graph alias page.
- **[P1] Citation jump.** Once ask/chat citations reliably open the right
  section in the detail pane, make that a browser assertion; it is the most
  important trust loop in the intelligence surface.
- **[P2] Theme/settings persistence.** Verify a non-default theme and backend
  settings survive reload, because that is useful regression coverage but not a
  core corpus workflow.

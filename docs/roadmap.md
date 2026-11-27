# Roadmap

Last PM review: 2026-11-26 (Lucid rename active; Plaid replacement queued next)
Repository audit: `4ff88df` baseline plus the 2026-11-23 documentation-only backfill review
Status reconciliation commit: `7a93637`

## Product Management Operating Model

This roadmap is the product source of truth. Keep it focused on user-visible
outcomes, milestone sequencing, and priority tradeoffs; keep detailed build
plans in `docs/plans/`; move completed plans to `docs/history/` once their
roadmap items are shipped and verified.

The maintenance process is documented in `docs/guides/roadmap-management.md`.

### Current Focus

Current implementation focus: **complete the Lucid rename**, including approved
logo integration, independent review, instance cutover and final validation.
Source implementation is in progress; no completed rollout is claimed. See the
[rename plan](plans/lucid-rename.md).

**Queued next, after the rename settles:** remove Teller.io integration and
integrate Plaid into the app using the successful
[Sandbox spike](history/plaid-sandbox-spike-2026-11-26.md). The user confirms
Teller's API is shut down; do not attempt live Teller enrollment, reconnect or
polling to validate this transition. The outcome is one supported Plaid financial
source, with Teller setup/acquisition/configuration removed while preserving the
generic ingestion architecture and unrelated sources. First reconcile the
[finance-source plan](plans/finance-sources-and-reconciliation.md) with this
replacement scope and define app-level acceptance; this is queued intake, not a
new implementation-ready plan or completed integration. License selection is
deferred; repository visibility remains private and live Plaid credentials
require the separately outstanding rotation before reuse.

Retained product context: **Milestone 3: Privacy and financial source integration**, using
the installed generic understanding and association foundation. The user
prioritized real cross-source evidence on 2026-11-25: order IDs often will not
carry across email, card activity and bank postings, so matching must also use
amounts, currencies, date roles, merchants and account/instrument evidence.
Fuzzy matches remain suggestions for review.

Next execution sequence:

1. Settle typed provider observations and sanitized fixtures on the existing
   shared lifecycle; retain authoritative structured fields without model re-extraction.
2. **Privacy read-only sync implemented, locally verified and installed**: encrypted setup,
   immediate native poll, versioned provider observations, generic transaction
   documents, Activity/history coverage and local-only processing. App/backend
   restarted and healthy; selected live-account acceptance remains open.
   See [acceptance evidence](history/privacy-read-only-2026-11-25.md).
3. **Teller read-only integration implemented and locally verified**: Lucid Archive-adapted
   external-browser enrollment, mTLS, explicit account selection, balances and
   mutable postings use the same encrypted secrets, native queue and generic
   pipeline. User authorized reuse of Lucid Archive's application/certificate in
   development mode for real accounts on 2026-11-26. Backend update installed
   and healthy; signed app relaunched and native Teller setup verified. Bank
   authorization/account selection and live acceptance remain open; no Lucid Archive
   enrollment tokens copied.
   See [acceptance evidence](history/teller-read-only-2026-11-25.md).
   Subsequent provider research found customer-posted July 2026 API-withdrawal
   notices; Teller is not an available live path. The replacement **Plaid spike
   passed real Sandbox OAuth/MFA, selected-account transaction reads, encrypted
   restart and replay checks** on 2026-11-26. Real-bank Trial preparation is
   deferred until the user's public naming/repository requirement is resolved;
   no current private repository publication is authorized. See
   [spike results](history/plaid-sandbox-spike-2026-11-26.md).
4. After Plaid replaces Teller, run a bounded cross-source pilot: email ↔ Privacy
   purchases, Privacy ↔ Plaid postings, then transfers between owned accounts. Narrow candidates with typed
   evidence; assess ambiguous pairs with D3 and require review before factual use.

See the [source integration plan](plans/finance-sources-and-reconciliation.md).
Further email-only hidden-ID experiments are deferred in favor of these natural
cross-source cases. Privacy implementation was subsequently authorized; live
credentials/history are not copied or imported implicitly. Deployment remains an
operational foundation and release backlog, not a prerequisite to this work.

Product decision (2026-11-14): keep the Python/Postgres client-server
architecture and independent web/Tauri/CLI clients. Prioritize an easier private
server installation and operation path. The native/embedded monolith is deferred;
Docker Compose remains the deployment baseline. There are zero users and no
legacy data to migrate, so new setup conventions need no compatibility bridge.

Deployment decision (2026-11-15): the current Apple M4 Mac is the first server
target (`linux/arm64` containers on its configured Podman 6 VM through Docker
CLI/Compose). Docker Desktop has not been tested. Distribute private GHCR images only under
personal `SharatVisweswara` (`sharatvisweswara`); all app-related GitHub work
stays in that personal namespace, never the work organization. These choices
unblock the full release build and Mac acceptance work.

Completed prerequisites: **D0 saved-backend startup/reload** (`b829fd2`) and
**D1 repeatable configuration/secrets** (`fa5f714`, merged in `4540983`). D1
passed fresh API/worker container checks and 209 focused regressions. After
integration, 516 backend tests passed (2 opt-in tests skipped) and all five
existing browser workflows passed. Broader manual onboarding acceptance remains
separate. See `docs/history/server-configuration-2026-11-14.md`.

Deployment and model foundations (retained status):

1. **Readiness and diagnostics (D2) complete** (`494c5e1`). Independent
   liveness/readiness, durable worker heartbeats, bounded dependency probes and
   remote CLI diagnostics passed 542 backend tests (2 opt-in skips) and real
   worker failure/restart checks. See `docs/guides/server-diagnostics.md`.
2. **P1 — Release and recovery (D3–D5).** Prepare versioned deployment,
   private authenticated access, backup/restore, upgrades, and a supported MCP
   connection path. D3 bundle preparation is integrated (`797cb9b`), including
   actual bundle backup/service-resume verification (`af0ceaa`). D5's SSH stdio
   launcher is integrated (`c4a46f7`), with 11 protocol/launcher checks and local
   Docker exec cleanup evidence; `9021c94` packages the verified executable
   unchanged beside the bundle configuration. Full pinned arm64 builds passed
   (`a73c0ae`, `c74d8f6`), and all 14 actual-inference/restart/source-deleted
   restore acceptance checks passed (`bc7b173`). Personal/private publication
   guards and early read-only preflight are integrated (`01a35b4`); actual GHCR
   publication/pull and released-version upgrade acceptance remain open. Local
   registry login is deferred until after these local checks by user preference.
   Local checks are now complete. GitHub's job-token namespace metadata calls
   failed closed in the publication preflights and read-only diagnostic; no
   images were published. The optional personal `read:packages` credential path
   is integrated (`417ec66`, 34 focused checks). Next human action: configure
   `LUCID_PACKAGE_READ_TOKEN` in this personal repository and personal GHCR
   login on the Mac, entering the token only in terminal prompts. Instructions:
   `docs/guides/server-release.md`.
   Native loopback SSH/MCP acceptance passed in `ec79bb9`, including strict key
   rejection, two sessions and disconnect cleanup; real desktop/separate-host
   acceptance remains open.
   The D4 baseline (`d25e8be`, `7d8557a`) passed source-deleted restore, retrieval,
   credential and interrupted-work checks; the JSON-settings follow-up (`7c89b81`)
   brings utility coverage to 61 passing tests. Released-image
   upgrade and migration-failure recovery remain open. See
   `docs/history/server-backup-restore-2026-11-14.md`.
3. **P1 — Server-side decision models (S1 screening complete, acceptance open).**
   `2a3b3ef` records real Strands, Laya, GLiNER and baseline runs on 128
   provisional synthetic messages. Production selection is **NO-GO**: quality
   and matched-risk results do not justify automatic policy replacement.
   Human-reviewed data, matched-risk validation and concurrent workload measurements on the selected
   M4 server remain gates;
   retain the current classifier. The user approved an optional shadow experiment
   on 2026-11-15: support one or multiple deciders with equal majority voting,
   explicit ties/unknowns and isolated ledger evidence. Backend/shadow work is
   implemented in `1c23584`, `5e823dd` and `fd29cc2`, with separate persisted
   reports and diagnostics. A synthetic real Laya+Ollama request passed through
   the assembled backend in 6.07 seconds. It remains opt-in and collects only
   on the ordinary all-mail classifier path. Combined verification passed 708
   backend tests (2 opt-in skips) and 14 standalone bridge tests. Automatic policy replacement and
   optional encoder release packaging remain gated on measured results. Owner:
   `docs/plans/server-decision-models.md`.

Existing feature closure remains bounded: snooze needs DST and reminder-loop
coverage; reader/onboarding need remaining acceptance checks; Slack needs
real-workspace verification and its original triage/capacity release gate.
Keep their remaining checks visible alongside the prioritized source work. Calendar,
synthesized reports, graph visualization, and the native rewrite remain deferred.

P1 initiative (updated 2026-11-22): **generic document understanding**
across every current input mode: independent multi-label classification,
multi-object extraction and class-guided summaries. Structured source fields and
available original text both participate. The user confirmed this shape after
the isolated Tev/NuExtract experiments; the six-phase integration plan was approved on 2026-11-22. Phases 1–5 are implemented and locally verified at an 8K classifier context,
without backward compatibility or old-data preservation work. Source evidence,
durable native jobs, generic registry dispatch, summaries, source inspection and
stage retries are in place. Phase 6 passed bounded local technical acceptance;
installation and activation are complete in the local walkthrough. A temporary
real-model note passed grouped extraction and summarization; representative
human quality review remains open. See [integration plan](plans/document-understanding-integration.md) and
[target design](architecture/document-understanding.md).

2026-11-23 addition: URL-free original views, constrained named-mention extraction,
rejection/verification and document-local identity resolution are implemented and
tested in source. Entity-only retry and source inspection are included. A frozen
24-document comparison plus eight fresh originals improves the reported ID/contact
mistakes but retains some promotional/category/role errors. See
[comparison](history/entity-pipeline-2026-11-23.md). Installed and relaunched in
the walkthrough with the selected D3 4B classifier at 8K. The completed email
body-link, summary-link and legacy entity-guardrail branches are integrated too;
combined verification passed 957 backend and 250 frontend tests.
The authorized frozen 105-document backfill completed at 23:20 Pacific on
2026-11-23: all runs succeeded after two summary-only recoveries preserving
completed stages. Current D3 8K, money-only Finance, extraction, summaries and
entities are included. Eleven summaries use excerpts and 49 documents reached
an entity candidate cap; completion is not a semantic-quality guarantee. The
controller is unloaded. See the [run record](history/library-backfill-2026-11-23.md)
and [source review](history/library-backfill-review-2026-11-23.md).

Current classification scope is personal: finance and travel, with order and
reservation extraction. Finance is limited to money, billing, payments and
financial-account activity; purchase/shipping/delivery status alone is not Finance.
The prompt-tuning utility is integrated, with an original-source comparison and
the adopted concise Finance policy in
[the tuning record](history/classification-prompt-tuning-2026-11-23.md).
Travel includes immigration/visa applications and updates
as a topic without visa-specific extraction. Engineering, work issues and software
releases are deferred. The named visa email is reanalyzed with this registry;
other policy-stale results require explicit retry rather than a bulk backfill.

The approved P1 sequence is **repair field roles/grouping and summaries →
persistent corrections → supervised document connections → Privacy/Teller**.
The first three foundations are installed; Privacy/Teller are now the next priority.
The user approved continuing on 2026-11-24. Quality repairs and persistent
corrections are merged into main and installed; Lucid has been relaunched. The
plan replaces the older engineering/Tev pilot
cohort with personal order/reservation correspondence and the installed D3 8K
foundation. Source review identifies date-role, object-grouping and
summary-direction defects to repair before matching. See the
[quality review](history/library-backfill-review-2026-11-23.md) and
[phase plan](plans/generic-knowledge-supervised-pilot.md). The
[implementation record](history/understanding-quality-2026-11-24.md) covers
registered source/role validators, held/estimated amounts, non-travel appointment
classification, summary rejection/fallback and entity consistency checks. Model
mistakes remain observable; no universal quality claim or corpus rerun is made.
Personal review is the default. The user approved current Amazon exact-order
pairs and a narrow standing exact-reference policy; rule confirmations carry
distinct lineage, and personal vetoes take precedence. Fuzzy matches remain
suggestions. No new hosted
data disclosure, source connection or automatic factual promotion is authorized.
Persistent corrections include categories, grouped details/names, undo and
summary refresh; see the [correction record](history/understanding-corrections-2026-11-24.md).
Supervised connection implementation and local verification now cover both
builders, review/undo, confirmed-only reads and source updates; see the
[connection evidence](history/document-connections-2026-11-24.md). The app/backend are installed and healthy. Matching is enabled only for the
user-approved private 24-document cohort, which has completed local analysis and
generation without stage failures. The user confirmed all ten current Amazon
exact-order pairs (five personally, five through an explicit instruction). The
approved generic policy layer is installed and enabled for the unchanged cohort; see the [pilot record](history/document-connections-pilot-2026-11-24.md).
A user-approved local fuzzy-assessment spike is complete: 31 real email-pair
families, 57 views, 342 native D3 judgments. Hidden-ID scores show overlapping
ranking signal; results stay in a private review packet, with no production
association or policy changes. See the [spike record](history/association-fuzzy-d3-spike-2026-11-25.md).
The hidden-ID intervention is a diagnostic, not a benchmark of naturally missing
financial references. Prioritize real Privacy/Teller records before further
email-only fuzzy experiments; no automatic fuzzy-confirmation policy is enabled.

Walkthrough repair requested 2026-11-15: **P0 source connection setup** now
validates supported source connections before persistence and atomically queues
the first native background poll, with correction/retry and visible sync status.
Final combined verification passed 752 backend tests (2 opt-in skips), 201
frontend tests, TypeScript/lint, and standalone Orca browser checks with
provider/indexing doubles. The reviewed follow-up fixes retained failure history
after successful sync recovery. Live-provider
acceptance remains open; retain `docs/plans/source-connection-startup.md` until
those checks pass. See `docs/guides/source-setup.md`. Updated native desktop and
Linux/arm64 backend/web builds were installed for the walkthrough after user
approval; app relaunch, exact running images, readiness and source-status API
checks passed, preserving the private configuration and existing data volumes.

The merged-work audit and current test outcomes are recorded in
`docs/history/roadmap-reconciliation-2026-11-14.md`. The browser failure recorded there was subsequently repaired in `b829fd2`.

### Execution Plan Index

Use this index during roadmap review to decide whether an item is ready for
implementation, still needs product shaping, or should be retired.

| Plan | Roadmap Area | Status |
|---|---|---|
| `docs/history/activity-stream-2026-11-16.md` | Milestone 6 / Operations UX | Installed after approved restart. Durable Activity history/current work, filters and global status verified; private configuration/data preserved. |
| `docs/plans/source-connection-startup.md` | Milestone 5 / Source setup | Implemented and deterministically verified, including standalone Orca browser/native-worker coverage; live-provider acceptance remains open. |
| `docs/plans/server-deployment.md` | Milestone 6 / Deployment & Operations | Operational baseline; release backlog pending credentials. Full arm64/M4 local acceptance and loopback SSH passed. Awaiting personal package-read secret and Mac GHCR login; nothing published. Release/pull, versioned upgrade and real desktop/separate-host acceptance remain open; these do not gate offline source work. |
| `docs/plans/server-decision-models.md` | Milestone 5 / Intelligence | Optional shadow ensemble implemented and verified: single/multiple deciders, majority voting, explicit ties/unknowns and ledger evidence. S1 production selection NO-GO; personal observations, reviewed data, contention and optional runtime release acceptance remain open. |
| `docs/plans/document-understanding-integration.md` | Milestone 5 / Generic knowledge | Shared foundation implemented, locally verified and installed: independent classification, NuExtract multi-object extraction, summaries, evidence, native jobs and UI/MCP inspection. Current D3 8K pipeline completed the authorized 105-document batch; source review identifies follow-up repairs and coverage limits. Broader human quality review remains. No compatibility work. |
| `docs/plans/generic-knowledge-supervised-pilot.md` | Milestone 5 / Generic knowledge | Phases 1–4 merged, locally verified and installed on 2026-11-24; matching enabled only for the approved cohort. Approved 24-document pilot completed; all ten current Amazon exact-order pairs user-confirmed. Generic exact-reference policy enabled for Amazon.com, preserving personal vetoes/provenance. Phase 6 Privacy/Teller is next; further email-only fuzzy experiments deferred. |
| `docs/future/native-local-desktop-scope.md` | Deferred platform research | Deferred by product decision on 2026-11-14; no Swift/Rust/SQLite rewrite scheduled. |
| `docs/future/local-decision-models.md` | Decision-model research | Candidate/runtime research supporting the server evaluation plan; embedded paths remain future options. |
| `docs/plans/agentic-chat-agno.md` | Milestone 5 / Intelligence | Conversation, streaming, opt-in Ollama smoke tests, and durable background turns implemented. Background strategy is resolved in `docs/history/agentic-chat-background-jobs.md`; reconcile older plan prose before archival. |
| `docs/history/agentic-chat-background-jobs.md` | Milestone 5 / Intelligence | Implemented and previously verified against Postgres/Procrastinate/Ollama; reload-safe turn state, replay, cancellation, and retry. |
| `docs/plans/onboarding-completion.md` | Milestone 5 / Connection UX | Saved-origin StrictMode regression fixed and real-stack suite green in `b829fd2`; remaining manual desktop/accessibility/endpoint acceptance stays open. |
| `docs/plans/reader-controls.md` | Milestone 5 / Reader | Preferences, Settings controls, reader integration, and browser coverage implemented; final acceptance review remains. |
| `docs/plans/snooze-remind-later.md` | Milestone 5 / Inbox | Snooze/cancel/release implemented with optimistic concurrency and worker recovery; DST behavior and reminder-loop browser coverage remain open. |
| `docs/plans/slack-integration.md` | Milestone 3 / Personal Streams | Summary connector and setup implemented with focused tests; real-workspace and release-gate validation remain open. |
| `docs/plans/intelligence-page.md` | Milestone 5 / Intelligence | History rail, richer cards, scoped queries, resume/re-run, and copy-with-citations shipped. Synthesized report is deferred pending corpus and model prerequisites. |
| `docs/history/inbox-bulk-actions.md` | Milestone 5 / Inbox & triage | Shipped and verified: `x` marking, Shift-click visible-range selection, atomic bulk archive/restore, batch undo, and deterministic inbox triage e2e coverage. |
| `docs/history/e2e-integration-test.md` | Milestone 5 / Quality | Inbox bulk triage, failed-document recovery, quarantine review, RSS ingestion, and citation jump are covered end to end. |
| `docs/history/command-center.md` | Milestone 4 / Command Center | Implemented in web UI and covered by e2e ingestion flow. Its scope is ingestion entry, not the independently shipped command-palette verbs. |
| `docs/history/full-themeability-plan.md` | Milestone 5 / UX polish | Implemented with named theme registry, runtime, Settings picker, tests, and `docs/guides/theme-development.md`. |
| `docs/history/entity-merge-alias.md` | Milestone 5 / Library & entities | Shipped and verified on `origin/main` through `edecec1`: migration normalization, canonical resolution, merge/alias service and API contracts, CLI/MCP curation, Entity Detail management UI, and real-stack E2E coverage. |
| `docs/history/selective-email-capture.md` | Milestone 3 / Personal Streams | Shipped and verified on `origin/main` through `5aec5ff`: Starred / Flagged default, explicit Capture all opt-in, safe status/settings controls, deterministic backend coverage, and real-stack API/worker/web/Playwright coverage. Richer capture rules remain deferred. |
| `docs/plans/calendar-integration.md` | Milestone 3 / Personal Streams | Deferred by product decision (2026-08-17). ICS-first planning and a provider assessment are complete; do not implement until the iCloud public-link versus authenticated CalDAV/Google OAuth decision is reopened. |
| `docs/plans/dev-streams.md` | Milestone 3 / Personal Streams | GitHub/Jira mutable-item model and cross-source reference extraction shipped; broader developer-source scope remains deferred. |
| `docs/plans/finance-sources-and-reconciliation.md` | Milestone 3 / Finance knowledge | Active P1: Privacy installed; Teller implemented, locally verified and installed in development mode with approved Lucid Archive application/certificate reuse. Backend healthy and native setup verified after relaunch; bank enrollment/live acceptance open. Next: bounded cross-source matching and transfers using generic extraction/association/review. CSV excluded; fuzzy matches remain suggestions. |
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
- [ ] **[P1] Privacy/Teller sources and reconciliation — read-only adapters locally verified.**
  Teller account postings/balances and Privacy merchant/funding evidence, linked
  to existing order/receipt emails and documents, with reviewable cross-account
  transfers and no duplicate spending. Privacy read-only sync is implemented
  and fixture-verified; installed app/backend healthy. Teller is implemented,
  tested and installed with approved Lucid Archive application/certificate reuse in
  development mode; native app relaunched with setup verified. Next: real enrollment and
  selected-account acceptance, then a bounded cross-source review pilot. CSV is
  out of scope; live enrollment/accounts/history remain an explicit gate. See
  `docs/plans/finance-sources-and-reconciliation.md`.
- [x] Selective email capture by user signal: Starred / Flagged is the default
  for new and existing email streams without `email_capture`; Capture all is an
  explicit opt-in. The shipped v1 records skipped/pending/indexed states,
  rechecks the standard IMAP `\Flagged` signal with bounded metadata work, and
  preserves indexed documents when a flag is removed. Deterministic backend
  integration and real-stack API/worker/web/Playwright coverage are included;
  richer rules such as labels, folders, colors, keywords, Boolean combinations,
  and provider-specific APIs remain deferred. See
  `docs/history/selective-email-capture.md`.
- [ ] Slack summary streams: OAuth, selected-channel activation, bounded
  summaries, and focused API/adapter/UI tests are implemented (`0f40b72`,
  `d010e55`). Real-workspace, privacy/rate-limit, and lower-noise triage/capacity
  release checks remain; see `docs/plans/slack-integration.md` and
  `docs/guides/slack-verification.md`.

## Milestone 4: Exploration UX

Purpose-built interface for navigating and discovering knowledge.

- [x] UI approach decided: independent React web client and Tauri shell over the HTTP API; native UI deferred
- [x] FastAPI HTTP API (`src/lucid/api/`) wrapping the service functions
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
  AI responses, a disposable `lucid_e2e` database, saved screenshots in
  `.e2e-artifacts/`, and seeded quarantine coverage.

The earlier P0 workflow baseline has recorded verification. The saved-origin startup/reload blocker was repaired in `b829fd2`, and all
five existing browser workflows passed again. Later merged features still have
the acceptance gaps below.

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
- [ ] **[P2] Snooze / remind-later acceptance.** Snooze, cancellation, the
  Snoozed view, optimistic concurrency, and due release are implemented
  (`88c4378`). Complete explicit DST ambiguity/gap handling and the real-stack
  reminder loop before closing `docs/plans/snooze-remind-later.md`.
- [x] **[P1] Saved filter combos.** Inbox and Archive filter combinations can
  be named, persisted locally, restored from the left rail, renamed, and
  deleted; invalid stored data and unavailable streams degrade safely.
- [x] **[P1] Explain a triage label.** Inbox items expose an accessible
  explanation with labels, classifier score, and matched rule; missing
  classifier rationale is reported explicitly rather than guessed.

### Reading & detail pane

- [x] **[P0] Citation jump.** Ask/chat citations now open the document and highlight the cited chunk.
- [x] **[P1] In-document find.** Reader-local find now searches normalized content with match navigation and active-match highlighting; citation jump remains supported.
- [ ] **[P2] Reader controls acceptance.** Font size, text width, and spacing
  preferences are implemented (`1f5b2f9`) with persistence, focused tests, and
  browser coverage. Finish the acceptance matrix in `docs/plans/reader-controls.md`
  before archival; do not rebuild the controls.

### Intelligence (ask / search / chat)

- [ ] **[P1] Generic document understanding.** Multi-label classification,
  multi-object extraction and class-guided summaries over structured fields plus
  original text from every current input mode. Phases 1–5 implemented and locally verified with an 8K classifier context; installed and enabled in the local walkthrough; broader human quality review remains;
  see `docs/plans/document-understanding-integration.md`.
- [ ] **[P1] Supervised association pilot.** Typed suggestions consume the shared
  understanding outputs. Explicit user confirmation gates all new pilot
  relationships used as facts; fuzzy matches remain reviewable. Builder/review/read
  implementation is installed; the approved 24-document local pilot produced ten
  Amazon exact-order suggestions, now explicitly confirmed by the user. A generic
  exact-reference permission layer is installed and enabled for the same cohort. Unmatched
  document/quality review and review-effort assessment remain open. See `docs/plans/generic-knowledge-supervised-pilot.md`.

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
- **[P2] Synthesized report view — deferred.** The merged Phase 3 design in
  `docs/plans/intelligence-page.md` is planning only. Reopen after corpus variety
  and generation quality support meaningful validation.

### Decision models

- [ ] **[P1] Evaluate local server-side triage decisions.** Compare task quality,
  calibration, latency, and memory for Strands/Laya/GLiNER against the current
  generative classifier. Preserve deterministic capture rules and independent
  labels. See `docs/plans/server-decision-models.md`, S1.
- [ ] **[P1] Integrate and operate the selected decision model.** A replaceable
  backend interface, explicit uncertainty/failure behavior, measured policy,
  versioned model artifacts, and diagnostics. Shadow interface/integration are
  implemented; automatic policy promotion and S4 runtime packaging still depend
  on useful S1 results and the deployment baseline.
- [x] **[P1] Support a shadow decision ensemble.** Optional local deciders,
  equal majority per independent label, single-decider pass-through, explicit
  ties/abstentions/failures and separate inspectable ledger evidence implemented
  in `1c23584`, `5e823dd` and `fd29cc2`. Current admission/quarantine behavior is
  preserved; opt-in all-mail classifier scope, not a completed personal-content
  experiment. See `docs/guides/decision-shadow.md`.
- [ ] **[P2] Extend decisions to routing/relevance.** Separate datasets and
  acceptance gates after triage is proven; no automatic entity merges or
  confidence-only factual verification.

### Library & entities

- [x] **[P0] Failed-document reprocess.** Failed documents can be reprocessed from Library/Settings/detail surfaces.
- [x] **[P1] Entity merge / alias.** Canonical redirects, alternate spellings,
  provenance, service/API/CLI/MCP contracts, Entity Detail management, and
  integration coverage shipped; see `docs/history/entity-merge-alias.md`.
- [x] **[P1] Column sort + density toggle on Library.** Library sorting by
  `created_at`, `updated_at`, or source now uses stable server-side pagination,
  URL-backed direction controls, and a locally persisted compact row mode.

### Cross-cutting

- [x] **[P0] Transparent backend activity.** Persistent Activity page with live
  source polling/sync and document stage/outcome records, honest current work,
  failure/empty-check visibility and application-wide entry point are implemented
  and verified. All 214 frontend tests, final 21 Activity tests, prior full
  backend baseline and seven exact-image container checks pass. Native/arm64
  builds were installed after approved restart on 2026-11-16; actual
  readiness/Activity API, worker, rendered production page and image identity
  checks passed, preserving configuration and data.
  See `docs/history/activity-stream-2026-11-16.md`.

- [ ] **[P0] Source connection setup acceptance.** Validation, atomic encrypted
  persistence plus initial durable poll, shared scheduler deduplication, and
  Command Center pending/retry/progress are implemented for email/RSS/GitHub/Jira;
  Slack queues only at explicit validated channel activation. Deterministic
  backend/frontend and standalone browser checks pass. Authorized disposable
  live-provider checks remain open in `docs/plans/source-connection-startup.md`;
  Slack's existing release gate remains separate.
- [x] **[P0] Command palette with verbs.** `CommandPalette` now runs archive for an eligible selected inbox item, reprocess for a failed selected document, ask about the selected content, and opens the Theme settings tab. Ineligible contextual actions are absent and archive is disabled while pending.
- [x] **[P1] Live keyboard-shortcut overlay.** `KeyboardHelp` and shared shortcut registry now exist.
- [x] **[P1] Processing visibility.** Settings exposes the processing queue and retry path; Activity now adds a durable stage/outcome timeline and global current-work/interruption indicator.
- [x] **[P2] Backend connection runtime.** First-run connection, saved-origin
  revalidation, compatibility/error states, retry, and safe endpoint replacement
  are implemented (`8b79339`) with focused tests.
- [x] **[P0] Saved-backend startup/reload recovery.** `b829fd2` fixes the
  cancelled StrictMode probe guard, preserves error/retry and endpoint isolation,
  and passes all five existing browser workflows.
- [ ] **[P2] Onboarding manual acceptance.** Finish the desktop, accessibility,
  narrow-window, HTTPS/CORS, and endpoint-switch matrix in
  `docs/plans/onboarding-completion.md`.
- [x] **[P1] Durable chat turns.** Procrastinate-owned execution, persisted
  events, reload replay, cancellation, and retry shipped (`0c2344b`); previous
  real Ollama verification is recorded in
  `docs/history/agentic-chat-background-jobs.md`.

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

- [ ] **[P1] Snooze reminder loop.** Add browser coverage of schedule → hidden
  from Focus → due release → resurfacing, plus stale cancellation and timezone
  boundaries.
- [ ] **[P1] Slack deployment verification.** Complete the real-workspace
  OAuth/channel/snapshot flow and bounded privacy/rate-limit checks; focused
  mocks alone do not establish the release gate.

## Milestone 6: Deployment & Operations

Install and operate one private Lucid server without a source-code build or
ad hoc configuration repair. Keep independent clients and the current
Python/Postgres/Procrastinate architecture.

- [x] **[P0] Restore a green client connection baseline.** Saved-origin
  startup/reload fixed in `b829fd2`; all five browser workflows passed (D0).
- [x] **[P0] Repeatable configuration and secrets.** `fa5f714` adds the current
  settings inventory, private persistent shared key, model overrides/probes,
  and fresh separate API/worker credential/restart verification (D1).
- [x] **[P1] Useful readiness and diagnostics.** `494c5e1` verifies bounded
  database/schema, native worker/queue and model checks with CLI reports (D2).
- [ ] **[P1] Versioned private deployment.** Release images/bundle, persistent
  storage/caches, ordered migrations, authenticated access, remote client origin
  setup, and tested advertised architectures (D3).
- [ ] **[P1] Backup restore and upgrades.** Restore database plus encryption key
  on a fresh server; verify connector access, library/query state, interrupted
  work recovery, and a safe versioned upgrade path (D4).
- [ ] **[P1] Remote-server MCP access.** A supported AI-client connection without
  exposing database credentials or installing the backend on each client (D5).

Plan: `docs/plans/server-deployment.md`. Multiuser accounts, Kubernetes, HA,
managed SaaS, native monolith packaging, and new sources are outside this
milestone. Close outcomes only after their deployment acceptance checks pass.

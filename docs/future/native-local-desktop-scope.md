# Native, local desktop scope

Date: 2026-11-14. Status: **deferred by product decision on 2026-11-14**.
Hermione retains its Python/Postgres client-server architecture and prioritizes
easier server deployment. Reopen this proposal only after an explicit change
in that direction. The analysis below is retained for reference, including its
original estimates and assumptions; it is not an active implementation plan.

## Original recommendation

Build a macOS app with **SwiftUI, AppKit where needed, and embedded SQLite**.
Use an embedded model runtime for embeddings and generation. Treat Windows and
Linux as future products rather than constraints on the first release.

This recommendation follows the stated priority: a native macOS experience,
without Docker, a database server, or infrastructure to operate. Zero users and
zero data to preserve make a direct replacement practical. Reuse product
behavior, prompts, fixtures, and lessons from the current implementation; do not
carry its deployment architecture forward solely for code reuse.

**Tauri + React + a Rust core is the strongest alternative** if preserving the
current UI and reaching a self-contained release sooner matters more than native
controls and interactions. Electron is feasible, but its bundled browser runtime
buys less for this particular macOS-first brief.

All three can use embedded storage and require no separately installed services.
Choosing a window framework does not remove the backend work.

## What “native and local” means in this scope

- Install and open one `.app`. No terminal setup, Docker, Homebrew, Python/Node
  installation, backend URL, database credentials, or separately installed Ollama.
- Store the library in Application Support: SQLite for structured state, managed
  files for originals and larger derived artifacts, a separate model directory.
  Secrets belong in Keychain.
- Import, browse, search, and run AI against acquired content locally. Network
  access is for explicitly configured sources, model downloads, and updates.
  Cloud inference is optional future work, never a prerequisite or silent fallback.
- Bundle a small embedding model if packaging permits. Download or import larger
  generation weights through the app, with progress, cancellation, integrity
  checking, disk estimates, and deletion. Offline AI requires those weights to be
  present; basic import, reading, and lexical search work before that.
- The app owns jobs, indexing, models, and recovery. No required background daemon
  or always-on HTTP API. Framework webview processes and bounded app-owned helper
  processes are compatible with this goal; a hidden Postgres server is not.
- Proposed initial hardware scope: Apple Silicon, with a 16 GB machine as the
  primary performance target. Benchmark 8 GB before promising support. Choose the
  minimum macOS version after checking the selected libraries; Intel is deferred.

The hardware, distribution, and model-download policies above are proposed
planning assumptions, not previously agreed product requirements.

## What exists today

The repository is materially larger than its original five-table description:
`src/hermione/models/knowledge.py` currently defines **19 application tables**.
A simple source-line inventory finds about 18.4k Python backend lines and 16k
TypeScript/TSX UI lines excluding frontend test files. These indicate breadth,
not a basis for mechanically estimating a rewrite.

| Area | Current evidence | Consequence for the scope |
|---|---|---|
| Desktop | `src-tauri/src/main.rs`, `src-tauri/tauri.conf.json` | A minimal Tauri shell exists. It does not own storage, inference, or workers. |
| UI boundary | `web/src/data/client.ts`, `web/src/data/http/client.ts` | Tauri or Electron can retain React and replace the HTTP adapter with typed IPC, including streaming and cancellation. Swift can reuse the behavior specification, not the React views. |
| Deployment | `docker-compose.yml`, `src/hermione/config.py` | Postgres, migration, API, and worker services are externally managed today; the client asks for a backend endpoint. |
| Storage | `src/hermione/models/knowledge.py`, `graph/service.py`, `streams/service.py`, `triage/service.py`, `chat/turns.py` | JSONB, arrays, pgvector, PostgreSQL full-text search, advisory locks, and row locks need redesigned equivalents. Changing a connection string is insufficient. |
| Retrieval | `src/hermione/query/service.py` | Preserve hybrid search, filtering, RRF, document deduplication, and citations; replace candidate retrieval and recalibrate scores. |
| Jobs | `src/hermione/workers/` | Replace Procrastinate, queue locks, scheduled polls, snooze processing, chat reconciliation, and retries. |
| Documents | `src/hermione/ingest/normalize.py`, `ingest/chunk.py` | Docling supplies structured content and page/section provenance as well as markdown. Parser replacement is a distinct workstream. |
| AI | `src/hermione/embed.py`, `llm.py`, `chat/agent.py` | Ollama/OpenRouter endpoints and Python Agno orchestration currently power embedding, enrichment, and chat. Embedded execution requires new adapters and a bounded tool loop. |
| Connectors/secrets | `src/hermione/ingest/streams/`, `secrets.py` | Preserve useful polling and dedup behavior; replace deployment secrets with native credential storage and reconsider OAuth assumptions. |
| External clients | `src/hermione/mcp/server.py`, `cli/` | MCP remains useful, but needs an explicit desktop lifecycle and ownership model. |

The older [Rust investigation](../future/rust-native-stack-investigation.md) is
background research. Its Postgres-based rewrite and queue recommendations do not
meet this brief. Existing architecture docs describe the current system; this
proposal does not silently change them or the roadmap.

## Swift, Tauri, and Electron

These are complete candidate configurations, not just interchangeable shells.
Relative footprint statements concern the app framework; model weights and
inference can dominate memory and disk in every option.

| Option | Pros | Cons | Fit for Hermione |
|---|---|---|---|
| **SwiftUI + AppKit; Swift core** | Native controls, selection, menus, shortcuts, accessibility, window behavior, and direct Apple framework integration. No browser runtime needed for the main UI. Straightforward path to PDFKit, Vision, Keychain, and Apple Silicon inference. | Rewrite the React interface and Python services. Rich markdown reading, large lists, text selection, and keyboard behavior still require careful work; budget for AppKit. Windows/Linux would need a new UI and platform adapters. | **Recommended** when macOS experience is the primary outcome. Largest UI replacement, clearest destination. |
| **Tauri + existing React; Rust core** | Reuse most UI code, themes, and frontend tests. Existing shell and typed data boundary provide a starting point. Embedded SQLite, Rust document libraries, and native inference are feasible. Smaller framework bundle than shipping Chromium. Cross-platform UI remains practical. | Main controls and reader remain web UI. Native polish requires platform work and possibly Swift bridges. WebKit behavior varies with macOS. Backend and job system still need replacement; Rust/TS plus native bindings increase integration work. | **Best compromise** for earlier delivery and future cross-platform reuse. |
| **Electron + existing React; TS/native core** | Reuse UI and keep most app coordination in TypeScript. Bundled Chromium gives a controlled rendering environment across platforms. Mature desktop APIs and web tooling. Can use embedded SQLite and app-owned workers. | Ships Chromium and Node, with corresponding baseline disk/memory and update obligations. UI remains web-based. Database/parser/inference addons need native packaging and may need Electron-specific rebuilds. Adds a new shell while an existing Tauri shell is available. | Viable if team expertise or a necessary Chromium capability justifies it. Third choice for this brief. |

Apple supports mixing [SwiftUI and AppKit](https://developer.apple.com/documentation/swiftui/appkit-integration).
Tauri's [process model](https://tauri.app/concept/process-model/) uses system
webviews rather than bundling them; on macOS this is
[WKWebView](https://tauri.app/reference/webview-versions/). Electron's
[process model](https://www.electronjs.org/docs/latest/tutorial/process-model)
combines a Node main process with Chromium renderers. Electron documents its
[native module rebuild requirements](https://www.electronjs.org/docs/latest/tutorial/using-native-node-modules).

These framework facts support the comparison; the ranking is a judgment based on
this project's priorities. No footprint or responsiveness benchmarks were run.

Two variants are worth keeping separate:

- **Swift UI + shared Rust core:** preserves the possibility of reusing storage,
  retrieval, and parsing on other platforms, but adds FFI, build, error, and
  cancellation boundaries. Do not pay that cost for hypothetical platforms.
  Use native libraries behind narrow interfaces where they solve a concrete need.
- **Any shell + bundled Python:** can remove user installation requirements and
  retain Docling. It does not inherently require a database server. However,
  Python/PyTorch assets, startup, signing, process lifecycle, and model packaging
  become shipped product responsibilities. Consider only as an explicit parser
  helper fallback if native extraction fails its quality gate. It is not the
  default target architecture.

## Proposed architecture

The native UI calls a shared application core directly. That core owns library
operations, ingest, retrieval, enrichment, conversations, and the durable job
runner. Persistence, parsers, inference, and connectors sit behind small
interfaces. The GUI does not communicate with itself through FastAPI.

**Storage and retrieval.** Use SQLite with explicit SQL access, for example
[GRDB](https://github.com/groue/GRDB.swift) for Swift, and FTS5 for lexical search.
Prefer direct control over retrieval tables and transactions rather than making
SwiftData the foundation of the search engine. SQLite runs
[without an intermediary database process](https://www.sqlite.org/serverless.html);
[FTS5](https://www.sqlite.org/fts5.html) provides lexical indexing and BM25 ranking.
Graph entities and typed links remain ordinary relational tables.

Design a fresh initial schema. Use join tables or deliberately scoped JSON in
place of arrays/JSONB. Keep original files immutable and addressable by content
hash; record parser/model versions on derived content. Design staging, atomic
publication, and orphan cleanup because filesystem writes and SQL commits are
not one transaction.

Keep embeddings associated with chunk IDs, model identity, dimension, and
normalization policy. Evaluate an in-process vector scan against an embedded
index/SQLite vector extension. Do not assume either is sufficient without a
benchmark. At 100k chunks, 768-dimensional float32 vectors alone occupy roughly
293 MiB before index and application overhead. An index must remain rebuildable
and follow deletes/reprocessing correctly.

Preserve RRF conceptually. FTS5 tokenization, syntax, and score direction differ
from PostgreSQL; old thresholds cannot be copied. Apply metadata filters to
candidate retrieval, then evaluate document deduplication and citation quality.

**Concurrency and jobs.** Give the application core ownership of writes. Use
short transactions, a serialized writer, bounded extraction/inference workers,
and durable jobs with attempts, due times, deduplication keys, cancellation,
checkpoints, and recovery after termination. Do not hold transactions across
network/model calls. SQLite [WAL](https://www.sqlite.org/wal.html) allows concurrent
readers and a writer; it does not create multiple concurrent writers.

Version one works while the app is running. Closing a window need not quit the
app; explicit Quit stops processing. On launch/wake, reconcile interrupted work,
poll overdue sources once, and resolve overdue snoozes. No promise of polling
while the app is quit or the Mac sleeps. An opt-in login/menu-bar mode is a later
feature with an explicit product cost.

**Document processing.** Define an app-owned canonical block representation with
headings, text, tables, page/section anchors, and stable chunk provenance. There
is no requirement to preserve Docling JSON. For Swift, evaluate
[PDFKit](https://developer.apple.com/documentation/pdfkit) for PDF access and
[Vision OCR](https://developer.apple.com/documentation/vision/recognizing-text-in-images)
for scanned pages. These are components, not proof of Docling-level layout or
table quality. DOCX, XLSX, MIME/email, and article extraction need additional
libraries or format-specific adapters.

Evaluate [Kreuzberg](https://docs.kreuzberg.dev/) for broad native extraction,
especially for Tauri. Its [installation documentation](https://docs.kreuzberg.dev/getting-started/installation/)
lists PDFium and optional OCR dependencies: audit the exact selected feature set
and bundle everything required. “Rust core” is not a guarantee of zero native
dependencies. Keep semantic chunking and citation anchors under application
control rather than accepting a parser's output without evaluation.

**AI.** Evaluate [MLX Swift LM](https://github.com/ml-explore/mlx-swift-lm), including
its embedding support, for the Swift route;
[llama.cpp](https://github.com/ggml-org/llama.cpp) is a candidate library with
Apple Silicon/Metal support and broader platform reach. Select one baseline
runtime after testing embeddings, structured extraction, streaming, cancellation,
and retrieval-grounded tool use. Do not ship two runtimes by default. Replace
Agno's Python loop with a bounded tool loop that preserves allowed tools,
timeouts, token/tool budgets, evidence collection, and durable conversation state.

Apple Foundation Models can be an optional backend, but not the only one:
[availability depends on device/region support and model readiness](https://developer.apple.com/documentation/foundationmodels/generating-content-and-performing-tasks-with-foundation-models).
This also does not establish a replacement for the embedding pipeline. Avoid
tying core library access to Apple Intelligence being enabled.

**MCP and CLI.** Bundle a small stdio bridge that clients can launch. It connects
to the application core through local IPC and can launch the app if necessary.
The app remains the storage/job owner; MCP processes do not each start a worker
pool or load another copy of the models. Define client approval and tool
permissions. The [official Swift MCP SDK](https://github.com/modelcontextprotocol/swift-sdk)
supports stdio servers. A small CLI can share this bridge; reproducing the
current backend endpoint configuration is unnecessary.

**Desktop and distribution.** Scope native menus, shortcuts, drag/drop, file
pickers, Finder reveal, window restoration, accessible controls, progress, and
Settings as product work. Use Keychain references in the database. Start with
direct distribution; include Developer ID signing, hardened runtime,
[notarization](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution),
and a clean-machine install test. App Store submission, deep Finder integration,
and a Share extension are separate scope. An isolated rich-content webview can
be considered for rendering if needed without making the entire app web UI.

## Release boundaries

| Capability | First useful native release | Follow-on parity / separate work |
|---|---|---|
| Capture | Notes, text/markdown, URLs, digital PDFs; originals retained | DOCX/XLSX and scanned PDF quality gates; local EML and supported attachments |
| Daily workflow | Inbox, library, reader, filters, archive/restore, bulk actions, undo, failed-job retry | Snooze, saved views, richer reader preferences and theme choices |
| Retrieval and AI | Offline lexical + semantic retrieval, summaries, cited Ask, persisted streaming Chat, cancel/retry | Full graph enrichment/curation, richer relationship expansion, existing tool breadth |
| Interoperability | Basic MCP capture/search/retrieval/answer through the app-owned core | Remaining entity/curation tools and selected CLI commands |
| Ongoing sources | Manual capture first | RSS, then IMAP selective capture/quarantine/attachments, then GitHub/Jira and cross-references |
| Desktop quality | Native interaction basics, Keychain, bounded work, recovery, model management, local diagnostics, signed installation | Optional background/login mode, notifications, share capture, richer Finder integration |
| Data safety | Consistent backup/export and restore of the new library; originals recoverable independently of indexes | More export formats; automated backup policies |

This is a deliberate smaller first release, not a claim of feature parity. Broad
file-format support and connectors are significant follow-on work. For the
parity estimate below, include DOCX/XLSX/scanned PDF, email/attachments, RSS,
GitHub/Jira, triage, entity merge/aliases, relationships, snooze, and remaining MCP
tools. Slack is a separate authentication/reliability assessment: current code
expects OAuth client configuration and a server callback. Do not ship a desktop
client secret as though it were confidential. Calendar is already deferred and
remains outside this scope.

Also excluded: remote backend operation, multiple clients over a network,
cross-device sync, multiuser support, Windows/Linux releases, graph visualization,
audio/video transcription, App Store release, pixel-for-pixel React theme parity,
and historical endpoint/CLI compatibility. These exclusions need no legacy
transition path because there are no users.

## Work packages and rough effort

Estimates assume one experienced engineer, full-time, familiar with the chosen
stack, with access to representative hardware. They include integration and
testing, but have low confidence until parser/inference feasibility is measured.
They are person-weeks, not promises of elapsed calendar time or agent throughput.

| Swift work package, in dependency order | Deliverable / completion gate | Effort |
|---|---|---:|
| 1. Feasibility and release contract | Agree hardware/formats/corpus size; evaluate parsers, embedded models, vector strategy, and a signed bundle | 1–2 weeks |
| 2. Application core and persistence | Fresh SQLite/files schema, job lifecycle, Keychain, bootstrap, recovery, backup/restore | 2–3 weeks |
| 3. Import and retrieval | Notes/URL/PDF pipeline, canonical blocks, anchors, FTS/vector fusion, rebuild/delete semantics | 2–3 weeks |
| 4. Embedded intelligence | Model install/runtime, summaries, cited Ask, chat tool loop and durable cancellation/retry | 2–3 weeks |
| 5. Native daily workflow | Three-pane UI, reader, search, capture, archive/undo, menus, keyboard/accessibility | 2–3 weeks |
| 6. MCP and release verification | App-owned IPC bridge, core MCP tools, packaging, clean-machine/offline/failure tests | 1–2 weeks |
| **First useful Swift release** | **The first-release column above** | **10–16 weeks** |
| 7. Remaining formats and workflows | Office/scanned documents, graph enrichment/curation, snooze, reader/settings breadth | 4–6 weeks |
| 8. Connectors and parity verification | RSS, IMAP capture/triage/attachments, GitHub/Jira, remaining tools, failure/authentication cases | 6–10 weeks |
| **Defined near-current parity** | **First release plus packages 7–8; exclusions above still apply** | **20–32 weeks total** |

UI work can overlap with core work on a team, but total effort does not simply
divide by headcount. Native parser quality or model constraints could require
reducing format coverage or revising these estimates.

| Route | First useful self-contained release | Defined near-current parity | Confidence / major variable |
|---|---:|---:|---|
| SwiftUI/AppKit + Swift core | 10–16 person-weeks | 20–32 total | Low until native reader, parser, and model choices are tested |
| Tauri/React + Rust core | 8–12 person-weeks | 14–24 total | Low; UI reuse helps, parser/inference and Postgres replacement remain |
| Electron/React + TS/native core | 8–12 person-weeks | 14–24 total | Low; TS coordination helps, native-addon integration may offset it |

The route estimates cover equivalent product behavior, but different native UI
outcomes. Tauri/Electron estimates do not include subsequently rewriting their
interfaces in Swift. A shell-only change is much smaller and does not satisfy
the requested local architecture.

## Risks and how to retire them

| Risk | Severity | Impact | Scoped mitigation / decision gate |
|---|---|---|---|
| Extraction quality falls below useful standards | High | Multi-column order, tables, email bodies, or page anchors become unreliable | Evaluate a 30–50 document fixture set including scans, tables, Office files, and email. Inspect reading order and source anchors. Retain originals and expose failures; choose a packaged helper or explicitly narrow support if needed. |
| Local models cannot perform reliable enrichment/tool use | High | Wrong entities, invalid structured output, weak answers, or long stalls | Test the actual tasks on target hardware. Gate on evidence/citation validity, tool limits, malformed output handling, and cancellation. Core reading/search must remain useful without generation. |
| Unified memory and thermal pressure | High | OCR, embedding, and chat compete with each other and the UI | Limit concurrent inference, unload idle models, schedule background enrichment below interactive work, and measure peak memory/energy on 8/16 GB machines. |
| Lost work, duplicate effects, or SQLite contention | High | Quit/crash/poll overlap causes corrupt workflow state or blocking UI | One write owner, short transactions, idempotent jobs, atomic publication, restart reconciliation, fault-injection tests, and consistent backup/restore. |
| Search relevance regresses | High | Removing Postgres changes tokenization, ranking, filters, and candidate recall | Build a fixed query/relevance set; compare recall, ranking, and filters. Benchmark 10k/100k chunks. Preserve citation provenance, not old score numbers. |
| Porting the entire app before it is usable | High | Rewrite expands to every old integration and blocks feedback | Ship the defined manual-capture/core release first; keep connector parity separately estimated. No historical data or API compatibility work. |
| Desktop credential/OAuth assumptions fail | High for affected sources | Connectors require unsupported callbacks, a backend, or embedded secrets | Assess each provider's installed-app authentication flow; use supported public-client flows or explicit token configuration. Defer integrations that cannot meet the no-backend constraint. |
| Framework-specific UI gaps | Medium | Swift reader/list behavior takes longer; Tauri WebKit differs; Electron behaves like a web app | Evaluate representative reader selection, 10k-item navigation, keyboard commands, VoiceOver, and native menus early in the selected route. |
| Unsafe acquired content or privileged bridges | High | HTML, documents, or model instructions reach file/credential capabilities | Isolate rendering, sanitize content, disable remote resource loading by default, and allowlist IPC/tools. For Tauri replace the current null CSP and scope capabilities; for Electron isolate/sandbox the renderer and expose a minimal preload API. |
| Signing and packaged dependencies | Medium–High | App works on the developer machine but fails elsewhere | Test a signed app early with all selected parser/runtime assets. No runtime Homebrew dependency. Audit redistribution licenses for libraries and weights. |
| Background expectations exceed desktop lifecycle | Medium | Feeds stop after Quit; snoozes do not fire during sleep | Document running/quit behavior, reconcile on wake, and scope an optional background mode separately. |
| New library becomes hard to recover | High once real use starts | A single user's entire corpus is lost or stranded | Version the new schema, test restore, keep originals recoverable, and make derived indexes rebuildable. Zero existing data removes legacy migration, not future upgrade responsibility. |

Electron's [security guidance](https://www.electronjs.org/docs/latest/tutorial/security)
and Tauri's [security model](https://tauri.app/security/) inform the bridge and
rendering work above. They do not replace application-level content and tool
permissions.

## Validation contract for future implementation

Before committing to the full rewrite, the feasibility package should demonstrate:

1. A packaged app launches on a clean Mac without Docker, database server,
   Python/Node installations, Ollama, or configuration files supplied by the user.
2. Notes, URLs, and representative PDFs preserve readable content and resolvable
   source anchors. Unacceptable documents fail visibly rather than silently
   becoming low-quality knowledge.
3. Local embeddings and a selected generation model perform the actual summary,
   entity, Ask, and tool-use tasks within agreed quality and memory budgets.
4. Proposed performance gates, to calibrate during feasibility: lexical results
   under 200 ms p95 and hybrid results under 1 second p95 at 100k chunks on the
   reference Mac, with model-cold and model-warm timings reported separately.
   Cold start and model loading are not hidden inside an average. No such results
   have been measured yet.
5. Interrupted ingest, chat, download, and stream polling recover without duplicate
   visible effects; cancel and Quit release work predictably. Delete/reprocess
   updates FTS, vectors, graph, and citations consistently.
6. With weights installed and networking disabled, import/reading/search/AI work
   on existing content. Remote source refresh fails clearly and non-destructively.
7. Two MCP clients plus the GUI share one library owner without duplicate models
   or processing. The bridge's app-launch and app-quit behavior is tested.
8. A backup containing database state and originals restores correctly; indexes
   can be rebuilt. Signing, dependencies, accessibility, and keyboard workflows
   are checked on the shipped artifact.

These are proposed acceptance criteria for later work. This scoping exercise
does not perform the spikes, benchmarks, porting, or destructive cleanup.

## Consequences of having zero users and zero data

Do not budget for a Postgres-to-SQLite data migrator, copying the Alembic history,
credential migration, old IDs/Docling JSON compatibility, dual database support,
parallel production runtimes, backward-compatible endpoints, or staged user
rollouts. Do not delete any local files as part of scoping.

During implementation, build against disposable new libraries, use the current
app as a behavioral reference, and cut directly to the new desktop architecture
after verification. Retire the superseded server/client/deployment paths rather
than maintaining them indefinitely. Update AGENTS.md, architecture docs, roadmap,
developer tasks, and installation guides at that point. The plan starts the new
library at schema version one and still includes future schema upgrades and
backups once real use begins.

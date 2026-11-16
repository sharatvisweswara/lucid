# Activity stream

Status: installed and verified for the walkthrough on 2026-11-16 after user-approved restart.

## Outcome

Hermione explains what it is doing without requiring backend logs. A permanent Activity page shows current work and chronological, durable records of source polls/syncs, document processing stages and outcomes, including no-result checks and failures. A link/status in the application shell keeps work discoverable from every page.

## Scope

- Record queued, running, completed, failed, skipped and interrupted sync/document work in a bounded persistent journal. Preserve source and document references, run grouping, timings and measured outcome counts.
- Instrument the shared source and ingestion paths, including normalization, chunking, embeddings, summaries, title derivation, entities and relationships. Preserve existing failure and selective capture semantics.
- Read current work from durable state; never present abandoned worker work as indefinitely running or silently claim it succeeded.
- Provide a thin `/api/activity` endpoint with bounded keyset pagination and category/status filters.
- Add Activity navigation, a current-work overview and readable event history, expandable details and document/source links. Refresh live history/current work while keeping older pages stable for reading. Expose stale/unavailable backend states and retry.
- Use fixed safe user-facing messages, finite measured counters and bounded titles. Never copy raw logs, exception traces, provider responses, credentials, message bodies or model prompts into the journal.

The journal starts with the update; older logs are not reconstructed. Diagnostic logs remain the technical troubleshooting surface. This slice covers source synchronization and document processing, not every HTTP request or model token. Query/chat activity may use their existing durable session histories; any lack of unified coverage must remain explicit in the guide.

## Build ownership

One supervised Orca worker owns backend journal, migration, instrumentation, API, backend tests and activity guide. Coordinator owns `web/`, this plan and roadmap; no overlapping edits. Isolated test database `hermione_activity_test` on the development Postgres only; never reset walkthrough data or call personal providers. Keep the installed walkthrough app/backend running until a verified build is ready and the user authorizes restart.

## Acceptance

- Source setup/scheduler/manual polling and success/failure/no-result runs produce durable understandable activity.
- Shared document pipeline shows stages and measured outcomes, including optional-stage failure without misreporting whole-document failure.
- Queueing, cancellation, worker loss/restart and telemetry failures preserve existing operational behavior and produce honest current-work visibility.
- Pagination is stable across equal timestamps and concurrent appends; filters and limits/cursors validated.
- Activity and shell show loading, empty, stale/error, busy/queued and worker-offline states; details identify the source/document and time, and older history remains readable while current work refreshes.
- Focused backend and frontend checks, migrations, production frontend/native build and browser verification pass. Record exact evidence and any remaining provider/runtime gates before marking done.

## Delivery

Implementation and build verification precede installation. Preserve private configuration, database/cache volumes and application icon. Do not claim installed behavior before verifying the running images/application.

## Verification and staged delivery

- Frontend commit `9492662` adds Activity route/navigation, global status link, separate Now/history surfaces, type/outcome filters, cursor paging, follow-one-run filtering, measured counts/timings, safe references and stale/error states. `6de0887` adds a five-second client refresh deadline, retaining request cancellation.
- Final full frontend suite: 214 tests / 44 files passed, including deadline, unknown-state and interrupted-global-status regressions. TypeScript and lint pass (two existing warnings). Native production build passes; a signed staged application preserves `icon.icns`. Linux/arm64 nginx web image is built and its source revision/static assets/configuration verified. These artifacts were subsequently installed after user approval.
- Orca browser at `http://127.0.0.1:5182/activity`: desktop 1280/1659 widths, narrow 600/390 widths, light/dark themes, filter interactions, run disclosure/filter, empty/failed/queued examples and stale/recovery checks passed. The narrow top bar was repaired to keep controls visible. Controlled synthetic examples are distinct from provider acceptance.
- Actual HTTP API on a separately created `hermione_activity_browser_20261115_test` database: shared `ingest_note` with controlled embedding wait and summary/entity doubles appeared live at the embedding stage, then emitted 20 persisted events and a succeeded result with real fixture document ID and measured chunk/vector counts. Stopping the exact fixture API produced a last-known-state warning; process restart recovered identical journal bytes and cleared the warning. Follow-one-run used the real API. No external inference/provider or private walkthrough data was used. Browser console had no warning/error entries or framework overlay.
- Backend worker reported 764 full-suite passes plus 2 opt-in skips and 5 separately approved migration compatibility passes. Independent review found native-state read failures masquerading as idle and completion-snapshot races. Backend commit `6e6f709` fixes those cases, preserves interrupted native work and honors newer retry evidence. Final 21 Activity tests pass. Frontend fixes `7faa88e` and `c9dcda9` handle unknown and interrupted state explicitly. Owned browser/API/Vite processes, fixture DB and ephemeral key have been removed. The exact frozen linux/arm64 backend image passed seven container checks: source identity for all 86 Python files/imports, fresh/repeated migrations, liveness/empty Activity, real queued job, real worker/heartbeat and safe missing-document outcome, exact history after API restart, and a bounded safe 503/recovery while the native worker table was locked. All fixture containers/network were removed.


The staged desktop/web code is `c9dcda9`; the backend build source is `cefc7a0` (including implementation `6e6f709`). Local image config IDs:

- Backend: `sha256:367fa4826e46e0f7a6143dfb71d43c6fa129bfad74af8576d9ab6c1d8c33cb57`.
- Web: `sha256:51c0b21a19387885f636d0e85bc46f69e189e78b6e4cb227ab99ddf9b94292af`.

These are local images, not registry publication evidence. A private `activity-update.json` receipt remains beside the walkthrough bundle, recording application/source/image identity and configuration fingerprints. The staged `release.env.activity-next` was consumed atomically as the installed image selection. After approval, the image selection and installed application were updated; the private operator configuration and database/cache volumes were preserved. The build helper was stopped with its cache retained. Completed implementation/review workers are released automatically by Orca.

Installation completed 2026-11-16: rollback application and image-selection copies were preserved; API/web/worker stopped gracefully, image selection changed atomically, and the existing migration/start wrapper succeeded. The Postgres container and volume stayed intact. The signed desktop application relaunched from the installed bundle (AppKit process verification), with its icon preserved. Actual bootstrap/readiness/Activity API and web Activity responses were HTTP 200, the worker was online, and API/worker/web image IDs matched the verified artifacts. The private operator file remained byte-identical with mode 0600.

The served production Activity page rendered navigation, Now and History without an error overlay or alerts; outcome filtering and reset passed. Native accessibility inspection was denied by macOS, so rendered acceptance used the production web client from the same frontend build, while native launch/source identity were verified programmatically. No provider sync or inference was triggered as an installation test. Activity history begins with this update; existing native work is represented by current snapshots. Private receipts are retained beside the walkthrough bundle; previous application/image selections remain available for rollback.

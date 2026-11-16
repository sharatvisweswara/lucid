# Activity stream

Status: implementation in progress (2026-11-15).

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

## Coordinator verification (in progress)

- Frontend commit `9492662` adds Activity route/navigation, global status link, separate Now/history surfaces, type/outcome filters, cursor paging, follow-one-run filtering, measured counts/timings, safe references and stale/error states. `6de0887` adds a five-second client refresh deadline, retaining request cancellation.
- Final full frontend suite: 214 tests / 44 files passed, including deadline, unknown-state and interrupted-global-status regressions. TypeScript and lint pass (two existing warnings). Native production build passes; a signed staged application preserves `icon.icns`. Linux/arm64 nginx web image is built and its source revision/static assets/configuration verified. These artifacts are staged, not installed.
- Orca browser at `http://127.0.0.1:5182/activity`: desktop 1280/1659 widths, narrow 600/390 widths, light/dark themes, filter interactions, run disclosure/filter, empty/failed/queued examples and stale/recovery checks passed. The narrow top bar was repaired to keep controls visible. Controlled synthetic examples are distinct from provider acceptance.
- Actual HTTP API on a separately created `hermione_activity_browser_20261115_test` database: shared `ingest_note` with controlled embedding wait and summary/entity doubles appeared live at the embedding stage, then emitted 20 persisted events and a succeeded result with real fixture document ID and measured chunk/vector counts. Stopping the exact fixture API produced a last-known-state warning; process restart recovered identical journal bytes and cleared the warning. Follow-one-run used the real API. No external inference/provider or private walkthrough data was used. Browser console had no warning/error entries or framework overlay.
- Backend worker reported 764 full-suite passes plus 2 opt-in skips and 5 separately approved migration compatibility passes. Independent review found native-state read failures masquerading as idle and completion-snapshot races; implementation and regression verification are closing those gaps, including keeping interrupted native work visible. Frontend fixes `7faa88e` and `c9dcda9` handle unknown and interrupted state explicitly. Owned browser/API/Vite processes, fixture DB and ephemeral key have been removed. Final backend commit/build and staged-install receipt remain before installation approval.

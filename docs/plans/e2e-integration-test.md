# End-to-End Integration Test Plan

## Goal

Create one repeatable integration test command that runs the real backend, real
web frontend, real worker, and a real browser walk through Hermione's core
product flows. The test should be suitable for local development now and CI
later.

The smallest useful product is a deterministic product walk:

1. Start the stack against a disposable `hermione_e2e` database.
2. Ingest real content through the app/API.
3. Wait for background processing to finish.
4. Verify the UI surfaces the ingested corpus correctly.
5. Save screenshots every run.

## Scope decisions

- **Run target**: `task e2e`.
- **Frontend runtime**: Vite via `npm`, not Tauri.
- **Browser runner**: TypeScript Playwright under `web/`.
- **Database**: a dedicated `hermione_e2e` database that is reset every run.
- **Backend services**: FastAPI API plus the procrastinate worker.
- **Ingestion coverage**: real note, URL, and file ingestion paths.
- **Screenshots**: always saved, not only on failure.
- **CI posture**: no dependency on public internet, local Ollama, OpenRouter, or
  model-specific phrasing.

## Architecture

Use a small orchestration script at the repo root and keep the browser tests in
the web package:

```text
scripts/e2e/run.mjs
scripts/e2e/reset_db.py
scripts/e2e/fake_openai_server.mjs
scripts/e2e/fixture_server.mjs
web/e2e/hermione.spec.ts
web/playwright.config.ts
web/e2e/screenshots/
```

`run.mjs` owns process lifecycle:

1. Start or verify Docker Postgres.
2. Drop and recreate `hermione_e2e`.
3. Run `uv run hermione-migrate` against the e2e database.
4. Start a local fake OpenAI-compatible server.
5. Start a local fixture HTTP server.
6. Start the FastAPI API against `hermione_e2e`.
7. Start `hermione-worker` against the same database.
8. Start Vite from `web/`.
9. Run `npm run test:e2e`.
10. Stop all child processes.

## Deterministic AI boundary

Hermione ingestion currently calls OpenAI-compatible embedding and chat clients.
The e2e test should keep those code paths intact but point them at a local fake
server.

The fake server should implement:

- `POST /v1/embeddings`: return fixed-size deterministic vectors based on input
  text.
- `POST /v1/chat/completions`: return deterministic JSON for summaries,
  entities, titles, and intelligence answers.

This still exercises the app's real client code, pipeline, chunking, database
writes, worker queue, and UI rendering. It avoids flaky CI failures caused by
network availability, model latency, or model output drift.

## Fixture Content

Use local fixtures only:

- A short note created through the UI.
- A URL pointing to the local fixture server, for example
  `http://127.0.0.1:<fixture-port>/apollo-project.html`.
- A small Markdown or text file uploaded through the UI.

The fixtures should mention stable entities such as `Apollo Project`,
`Hermione`, and `Ada Lovelace` so the entities and graph surfaces have
predictable content.

## Browser Walk

The first Playwright spec should cover the core user flow:

1. Open the Vite app.
2. Configure the backend origin in onboarding.
3. Open the command center.
4. Ingest a note.
5. Ingest a fixture URL.
6. Upload a fixture Markdown/text file.
7. Wait until the ingested documents are `ready`.
8. Verify Inbox shows the new documents.
9. Verify Library shows and filters the documents.
10. Open a document detail pane and verify body, summary, and metadata.
11. Open Entities / Graph alias and verify extracted entities appear.
12. Open Intelligence and run one deterministic query against the corpus.
13. Open Settings and verify the backend connection surface.
14. Save screenshots after each major screen.

## Out of scope for v1

- Tauri desktop testing.
- Public internet URL ingestion.
- Real Ollama/OpenRouter model calls.
- Email, GitHub, Jira, and RSS polling.
- Quarantine flows, unless a natural UI path creates quarantine rows.
- Visual diff thresholds. Screenshots are evidence first; assertions remain DOM
  and API-state based.

## Suggested build order

1. Add `web/playwright.config.ts` and a minimal `web/e2e/hermione.spec.ts` that
   can open the app and save screenshots.
2. Add the e2e database reset script.
3. Add the fake OpenAI-compatible server.
4. Add the local fixture content server.
5. Add the root runner that starts API, worker, Vite, and Playwright.
6. Wire `task e2e`.
7. Expand the spec to cover note, URL, and file ingestion.
8. Add CI once the local command is stable.

## Success criteria

- `task e2e` can be run repeatedly on a developer machine without manual setup
  beyond normal project dependencies and Docker Postgres.
- The test resets only `hermione_e2e`, never the developer's normal database.
- At least one document from each ingestion path reaches `ready`.
- Inbox, Library, document detail, Entities/Graph, Intelligence, and Settings are
  verified in the browser.
- Screenshots are saved every run in a predictable artifact directory.
- The same command can be used in CI with no external network or AI dependency.

## Open questions

- Should screenshots live under `web/e2e/screenshots/` during local runs, or
  should the runner write them to an ignored root-level artifact directory such
  as `.e2e-artifacts/`?
- Should CI archive traces/videos in addition to screenshots?
- Should the first version include a seeded quarantine row for page coverage, or
  wait until quarantine can be produced by a real user flow?

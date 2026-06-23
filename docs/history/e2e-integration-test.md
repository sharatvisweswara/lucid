# End-to-End Integration Test

## Status

Implemented.

Hermione now has a deterministic end-to-end product harness driven by
`task e2e`.

## What shipped

- Root runner at `scripts/e2e/run.mjs` that starts:
  - Docker Postgres
  - disposable `hermione_e2e` database reset + migrations
  - deterministic fake OpenAI-compatible server
  - local fixture server
  - FastAPI API
  - worker
  - Vite
  - Playwright
- Browser test at `web/e2e/hermione.spec.ts`
- Playwright config at `web/playwright.config.ts`
- Seed/reset helpers under `scripts/e2e/`
- Local fixtures for note, URL, and file ingestion
- Root-level ignored artifact output in `.e2e-artifacts/e2e/`
- Screenshot capture on every run
- No video or trace capture for v1
- Seeded quarantine row for page coverage

## Current covered walk

The harness proves the smallest useful end-to-end product flow:

1. Open the web app.
2. Configure backend onboarding.
3. Ingest a note.
4. Ingest a local fixture URL.
5. Upload a local text fixture.
6. Wait for worker processing to complete.
7. Verify Library and document detail rendering.
8. Verify entities/graph alias coverage.
9. Verify deterministic Intelligence search.
10. Verify Quarantine page coverage.
11. Verify Settings backend connection + processing surface.
12. Save screenshots for each major screen.

## Key design choices kept

- Real backend, real worker, real browser.
- No external network dependency.
- No live Ollama/OpenRouter/OpenAI dependency.
- Assertions stay focused on stable product behavior, not model phrasing.
- The harness resets only `hermione_e2e`.

## What should roll into E2E next

The harness exists now. The next work is product-flow coverage, not new test
infrastructure.

- Inbox triage loop: inspect → archive → next item
- Failed-document recovery via `REPROCESS`
- Quarantine review/disposition actions once finalized
- At least one true stream flow such as RSS or email polling
- Citation jump from intelligence answer/search into the right document section
- Force-directed graph view once shipped
- Theme/settings persistence as low-priority regression coverage

## Notes

- Screenshots live in `.e2e-artifacts/`, not under `web/`.
- The first version intentionally skips traces/videos.
- The quarantine page is covered today through a seeded row, not a natural
  ingestion path.

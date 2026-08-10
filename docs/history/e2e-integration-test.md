# End-to-End Integration Test

## Status

Implemented.

Hermione now has a deterministic end-to-end product harness driven by
`task e2e`.

## What shipped

- Root runner at `scripts/e2e/run.mjs` that uses:
  - Docker Postgres by default, or a configured isolated Postgres instance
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
- Seeded Inbox, failed-document, and distinct quarantine-review fixtures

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
10. Verify bulk Inbox triage: multi-select, archive, and undo/restore.
11. Verify recoverable and terminal failed-document states, Retry behavior, and
    worker recovery.
12. Verify Quarantine review details, admission into Inbox/Library, and reject
    undo.
13. Verify Settings backend connection + processing surface.
14. Save screenshots for each major screen.
15. Create and force-poll a local RSS stream, then verify its admitted item
    reaches `ready` and is visible in the Streams Library view.
16. Run a deterministic Ask query, verify the worker-produced citation anchor,
    open its document, and assert the cited passage receives the visual flash.

## Key design choices kept

- Real backend, real worker, real browser.
- No external network dependency.
- No live Ollama/OpenRouter/OpenAI dependency.
- Assertions stay focused on stable product behavior, not model phrasing.
- The harness resets only `hermione_e2e`.

## What should roll into E2E next

The harness exists now. The next work is product-flow coverage, not new test
infrastructure.

- RSS polling/import, admission, ready-state processing, and visible Library
  rendering are covered by a local fixture; email polling remains a follow-up.
- Citation jump from intelligence answer/search into the right document section
  is covered by the deterministic Ask flow above.
- Force-directed graph view once shipped
- Theme/settings persistence as low-priority regression coverage

## Notes

- Screenshots live in `.e2e-artifacts/`, not under `web/`.
- The first version intentionally skips traces/videos.
- The harness can reuse a configured isolated Postgres instance through
  `E2E_DATABASE_URL`; this avoids colliding with a running development stack.

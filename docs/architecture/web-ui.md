# Web UI and HTTP API

How the human-facing surface of Hermione is built and how it connects to the
backend. This is the as-built design; the route reference and run instructions live
in `docs/guides/api.md`.

## Two surfaces, one backend

Hermione exposes the corpus two ways. The MCP server serves AI clients. The web UI
serves the human. Both sit on top of the same Python service functions
(`hermione.query`, `hermione.graph`, `hermione.streams`, `hermione.triage`,
`hermione.ingest`); neither owns business logic.

The web UI is a local React app served alongside the backend. It talks to a FastAPI
HTTP layer (`src/hermione/api/`) mounted under `/api`. Native packaging (Tauri,
SwiftUI) is deferred; the design stays platform-agnostic so a native shell can wrap
the same app later.

## Mental model and layout

Inbox-first. The day-to-day job is processing incoming stream activity, like a mail
client, so the inbox is the landing surface; search ("Ask") is a tool you invoke,
and graph exploration is on demand. The app is a three-region shell used across every
page: a left nav rail, a context-dependent center list, and a right detail pane, with
a Cmd-K command palette over the top. The interface is information-dense,
reading-first, and keyboard-driven.

## The HTTP API layer

`src/hermione/api/` is a thin adapter, not a second implementation. Each route wraps
one service function and returns JSON. The structure:

- `app.py` — the FastAPI app and CORS.
- `schemas.py` — Pydantic response models.
- `errors.py` — uniform error envelope: `{ "error": { "code", "message" } }` with the
  right HTTP status. No route returns an unstructured 500.
- `routers/` — one module per resource group (capabilities, inbox, library,
  documents, query, entities, streams, ingest).

Serialization rules the frontend depends on: UUIDs are strings, enums are their string
values (`status: "ready"`, `disposition: "quarantined"`), and **response models emit
the exact field names and shapes the frontend types declare**. That alignment is
deliberate — it means the client deserializes API JSON straight into its types with no
translation layer. Adding a field to a service result means updating the Pydantic
model and the frontend type together; there is no third mapping to keep in sync.

## The frontend data seam

Every data access in the web app goes through one typed interface, `DataClient`
(`web/src/data/client.ts`). Components and TanStack Query hooks call `dataClient`;
they never `fetch` directly. Two implementations satisfy the interface:

- `mockDataClient` — returns in-repo fixtures with tunable latency and error
  injection. Used to build and iterate on look and feel with no backend.
- `httpDataClient` — `fetch` calls to `/api`, parsing the error envelope back into the
  `{ code, message }` shape the UI expects.

`web/src/data/index.ts` selects between them by env var
(`VITE_DATA_CLIENT=http` → HTTP, otherwise mock). Nothing above the seam knows which
is mounted. This is what let the UI be built entirely against mocks first and then
integrated against the real backend by swapping one implementation, with no component
changes.

## Capabilities and gating

`GET /api/capabilities` returns feature flags (`triage`, `handled_state`,
`dev_streams`, `graph_viz`). The UI reads them to hide features whose backend isn't
present, rather than showing dead controls. Current state: `triage=true`, the rest
`false`.

The one method with no backend is `archiveInboxItem` — it throws `unsupported` and the
UI gates it behind `handled_state`. Read/unread/archived state needs a `documents`
column and migration; until that lands, the inbox can mark items admitted/rejected
(triage) but cannot archive to reach an empty state. See the `handled_state` gap in
`docs/guides/api.md`.

## Source-type and link-type registries

Mixed lists stay scannable because each source kind (document, url, note, email, rss,
calendar, and the not-yet-built github/jira) and each link type (same-topic, supports,
contradicts, references, reply-to, github-jira) maps to a consistent icon and color
through a typed registry in `web/src/lib/registries/`. Unknown types degrade to a
neutral fallback rather than breaking.

## Stack

React + TypeScript + Vite, Tailwind for tokens, Radix primitives via shadcn/ui for
accessible headless components, TanStack Query for data, TanStack Virtual for the feed
and library lists, TanStack Router for routing. Selection and filters live in the URL
so views are linkable and back/forward works.

## Scope deferred

- Handled-state (archive / read / unread) — pending a schema decision.
- Visual force-directed graph rendering — entity pages come first.
- Timeline views, collections (modeled as saved filters, not a schema concept).
- App-level settings in the UI: env/config-file values (poll interval, backfill,
  model endpoints) are operator config and are deliberately not surfaced or editable
  in the UI. Per-stream tuning (interval, triage config) is editable via
  `PATCH /api/streams/{id}`.
</content>

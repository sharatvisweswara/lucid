# Web UI and HTTP API

How the human-facing surface of Hermione is built and how it connects to the
backend. This is the as-built design; the route reference and run instructions live
in `docs/guides/api.md`.

## Two surfaces, one backend

Hermione exposes the corpus two ways. The MCP server serves AI clients. The web UI
serves the human. Desktop, mobile, and CLI clients follow the same split model:
they are clients of the backend, not owners of backend state. All frontends sit
on top of the same Python service functions
(`hermione.query`, `hermione.graph`, `hermione.streams`, `hermione.triage`,
`hermione.ingest`); neither owns business logic.

The web UI is a standalone React app. It talks to a FastAPI HTTP layer
(`src/hermione/api/`) mounted under `/api`. Tauri is only a shell around that web
client now; it does not start or supervise the backend.

## Mental model and layout

Inbox-first. The day-to-day job is processing incoming stream activity, like a mail
client, so the inbox is the landing surface; search ("Ask") is a tool you invoke,
and graph exploration is on demand. The app is a three-region shell used across every
page: a left nav rail, a context-dependent center list, and a right detail pane, with
a Cmd-K command palette over the top. The interface is information-dense,
reading-first, and keyboard-driven.
The inbox view also shows its core shortcuts inline so selection and triage
commands are discoverable without opening the help dialog.
When an inbox item is archived, the UI advances selection to the item below it,
or the one above it if there is no lower item.

## Stream modes: what reaches the inbox

The inbox is deliberately selective — it is not a catch-all for every ingested item.
Each stream has a `mode` (a column on `streams`, not a config blob):

- **`inbox`** — items are surfaced in the inbox for processing to empty. RSS defaults
  here: the action is read it, archive it.
- **`capture`** — items are ingested into the corpus (searchable, linkable, in Library
  and Ask) but never appear in the inbox. Email defaults here: you already triage mail
  in a real mail client, so Hermione just preserves it, it doesn't ask you to monitor a
  second inbox.

Mode is set per stream (kind-based default at creation, editable in Settings →
Subscriptions). The inbox feed query filters to `inbox`-mode streams; capture-mode
items are reachable only through Library, Ask, and entity/link traversal.

## Inbox state: active vs archived

Handled-state is a single two-value axis, separate from the triage disposition:

- **active** — in the inbox, needs attention.
- **archived** — handled, cleared from the inbox, still in the corpus and queryable.

Stored as a nullable `archived_at` timestamp on `documents` (null = active). There is
no third "read/seen" state and no unread styling or count — an item is either in the
inbox or it isn't. This keeps the inbox from accruing the unread-badge pressure of a
real mail client. Archiving never removes an item from the corpus; it only clears the
triage view. Triage disposition (`indexed`/`quarantined`/`rejected`) is the orthogonal
"does this belong in the corpus" axis and is unaffected.

Snooze is a temporary visibility overlay, not another handled state. A future
`snoozed_until` hides an active Inbox document from Focus while retaining it in the
corpus; a worker releases it by clearing that field and setting `resurfaced_at`, which
orders it ahead of ordinary newly ingested items. Snoozed items are managed in their
own Inbox segment. Hermione does not send external reminder notifications: a running
foreground Inbox refreshes periodically and an Inbox read recovers reminders that
became due while the worker was unavailable.

## Quarantine page (separate from inbox)

`/quarantine` is a separate page for adjudicating items the triage classifier held
back. It is not the inbox.

- **Inbox** (`/`) — indexed items from inbox-mode streams: read, archive. Active and
  Archived segments only.
- **Quarantine** (`/quarantine`) — ledger rows the classifier quarantined. These have
  no document yet (no summary, chunks, entities, or links). The reviewer reads the
  subject, sender, classifier scores (full breakdown), the rule that fired, and a
  retained raw-message preview, then admits (re-ingests the email via IMAP) or rejects
  (with a reason from a provisional vocabulary: promotional, not_relevant, spam,
  duplicate, other).

The quarantine page is NOT mode-scoped: it lists held-back items from all streams,
including capture-mode email streams. The inbox feed never includes quarantine items.
The quarantine detail pane is its own component that reads from ledger data and never
calls `useDocument` — there is no document to fetch.

## The HTTP API layer

`src/hermione/api/` is a thin adapter, not a second implementation. Each route wraps
one service function and returns JSON. The structure:

- `app.py` — the FastAPI app and CORS.
- `schemas.py` — Pydantic response models.
- `errors.py` — uniform error envelope: `{ "error": { "code", "message" } }` with the
  right HTTP status. No route returns an unstructured 500.
- `routers/` — one module per resource group (capabilities, inbox, quarantine, library,
  documents, query, entities, streams, ingest). `inbox` handles active/archived feeds
  and archive/unarchive; `quarantine` handles the held-back ledger rows (list, detail,
  admit, reject).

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
- `httpDataClient` — `fetch` calls to the selected backend origin, parsing the error
  envelope back into the `{ code, message }` shape the UI expects.

`web/src/data/runtime.tsx` owns runtime client selection. In normal HTTP mode it
stores one backend origin in local storage and verifies `/api/bootstrap` during
onboarding before switching the app to that endpoint. In mock mode (`VITE_DATA_CLIENT=mock`)
it mounts the in-repo mock client instead. Nothing above the seam knows which
client is active.

## Capabilities and gating

`GET /api/bootstrap` and `GET /api/capabilities` tell frontends what backend they
reached. The bootstrap payload is the onboarding handshake: product name, backend
version, API compatibility version, capability flags, and supported stream kinds.
The UI uses those flags to hide features whose backend isn't present, rather than
showing dead controls. Today only RSS connector creation is enabled; secret-backed
connectors stay out of the client surface until the backend has a shared secret store.

## Source-type and link-type registries

Mixed lists stay scannable because each source kind (document, url, note, email, rss,
calendar, and the not-yet-built github/jira) and each link type (same-topic, supports,
contradicts, references, reply-to, github-jira) maps to a consistent icon and color
through a typed registry in `web/src/lib/registries/`. Unknown types degrade to a
neutral fallback rather than breaking.

## Theme runtime

The web app theme system is implemented as a typed registry in
`web/src/theme/` and applied at runtime through CSS custom properties on the
root element. Theme selection is persisted in local storage with migration from
the legacy `hermione-theme` key. Implementation details and the add-a-theme
workflow are documented in `docs/architecture/themes.md` and
`docs/guides/theme-development.md`.

## Stack

React + TypeScript + Vite, Tailwind for tokens, Radix primitives via shadcn/ui for
accessible headless components, TanStack Query for data, TanStack Virtual for the feed
and library lists, TanStack Router for routing. Selection and filters live in the URL
so views are linkable and back/forward works.

## Scope deferred

- Selective email capture by user signal (label/star) — see `docs/roadmap.md`.
  Capture-mode email currently ingests by mailbox/folder; signal-driven selection is
  separate from the inbox-mode work.
- Visual force-directed graph rendering — entity pages come first.
- Timeline views, collections (modeled as saved filters, not a schema concept).
- App-level settings in the UI: env/config-file values (poll interval, backfill,
  model endpoints) are operator config and are deliberately not surfaced or editable
  in the UI. Per-stream tuning (interval, triage config) is editable via
  `PATCH /api/streams/{id}`.
</content>

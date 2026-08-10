# Command Center implementation plan

## Status

Implemented. The web app now has `CommandCenter`, note/URL/file ingest hooks,
Command Center sections, shell wiring, a top-bar "New Entry" trigger, and e2e
coverage for the note, URL, and file ingestion path. This plan does not cover
command-palette verbs; those are independently tracked in the Milestone 5
roadmap item.

## Goal

Build the "Command Center" — a right-side slide-in drawer for capturing and
configuring content from anywhere in the web UI. It unifies four add flows the
backend already supports: quick notes, URL capture, file upload, and data-stream
(connector) setup. Based on the prototypes in `local/command_center_note_file_entry/`
and `local/command_center_stream_setup/`.

## Scope decisions (settled)

- **Drawer contents**: all four sections — Quick Note, URL capture, File drop,
  and a Data Streams tab.
- **Streams home**: stream *management* stays in the Settings page. The drawer's
  Data Streams tab only *adds* a connector and links to Settings for the rest.
  No new top-level Streams nav item or page.
- **Trigger & fidelity**: open from the existing "+ New Entry" button in the left
  rail plus a keyboard shortcut. Build with the app's existing primitives (Radix
  Dialog, lucide icons, the `ui/` kit) — not Material Symbols or raw prototype
  markup. Match the prototype's layout and Paper Dark styling, not its DOM.

## What already exists (reuse, don't rebuild)

- **Theme**: the app already ships the Paper Dark tokens (`surface-container-*`,
  `primary` gold, `outline-variant`, `paper-texture`) and "Knowledge Workbench"
  branding. No theme work needed.
- **Data client**: `DataClient` already declares and implements (mock + http)
  `ingestUrl`, `ingestNote`, `ingestFile`, and `addStream` /`getStreams`.
  See `web/src/data/client.ts`, `web/src/data/mock/client.ts`,
  `web/src/data/http/client.ts`.
- **Backend**: endpoints exist — `POST /api/ingest/url`, `POST /api/ingest/note`,
  file upload, and `POST /api/streams`. No backend changes.
- **Stream add form**: `SettingsPage.tsx` already has a working "Add feed" form
  calling `useAddStream`. The drawer's Data Streams tab mirrors this.
- **"+ New Entry" button**: present in `LeftRail.tsx` (dark mode) but has no
  `onClick` — this becomes the drawer trigger.
- **Dialog primitive**: `web/src/components/ui/dialog.tsx` wraps Radix Dialog but
  is centered-modal only. The drawer needs a right-anchored variant (see below).

## Gaps to fill

1. No React Query mutation hooks for ingest. `useAddStream` exists; the three
   `useIngest*` hooks do not. Add them.
2. No drawer/sheet component. Either extend `ui/dialog.tsx` with a right-anchored
   content variant or add a small `ui/sheet.tsx`. Radix Dialog already handles
   focus trap, overlay, and Escape, so this is a styling/animation wrapper.
3. No shared open/close state for the drawer. `AppShell` owns sibling overlay
   state (command palette, keyboard help) — the Command Center follows the same
   pattern.

## File-by-file changes

### New files

- `web/src/components/shell/CommandCenter.tsx` — the drawer shell: header,
  tab switcher (Notes / Files / URLs / Data Streams), footer (Discard / Ingest).
  Owns the active-tab state and renders one section at a time.
- `web/src/components/shell/command-center/QuickNoteSection.tsx` — textarea →
  `useIngestNote`. Title is optional; derive a fallback title from the first line
  if empty.
- `web/src/components/shell/command-center/AddDocumentsSection.tsx` — URL input →
  `useIngestUrl`, plus a drag-and-drop / file-picker zone → `useIngestFile`.
  Accept PDF, Markdown, images; enforce the 25 MB cap client-side.
- `web/src/components/shell/command-center/DataStreamsSection.tsx` — connector
  cards (RSS, IMAP, GitHub, Jira) and an RSS setup form → `useAddStream`. Non-RSS
  connectors that need secrets link to Settings / the CLI (mirrors how
  `SettingsPage` already gates `github`/`jira` behind `task cli … add`).
- `web/src/components/ui/sheet.tsx` *(optional)* — right-anchored Radix Dialog
  variant if we don't fold it into `ui/dialog.tsx`.

### Modified files

- `web/src/data/hooks.ts` — add `useIngestNote`, `useIngestUrl`, `useIngestFile`,
  following the `useAddStream` shape. On success invalidate
  `queryKeys.inbox("all")`, `queryKeys.library({})`, and
  `queryKeys.processingQueue` so new items appear without reload.
- `web/src/components/shell/AppShell.tsx` — add `commandCenterOpen` state, render
  `<CommandCenter open … onOpenChange … />`, and pass an `onOpenCommandCenter`
  callback down to `LeftRail`. Add a keyboard shortcut (e.g. `c` for "capture",
  or `Cmd+Shift+N`) in the existing `keydown` handler, and close on `Escape`
  alongside the other overlays.
- `web/src/components/shell/LeftRail.tsx` — wire the existing "+ New Entry" button
  to `onOpenCommandCenter`; surface it in light mode too (currently dark-only).
- `web/src/components/shell/TopBar.tsx` *(optional)* — point the inbox-mode add
  affordance at the drawer for a second entry point.

## Drawer behavior

- Slides in from the right (translate-x), ~480px wide, full height, with the
  `paper-texture` overlay and `surface-container-high` background per the
  prototype. Backdrop blur over the rest of the app; click-outside and Escape
  close it. Radix Dialog gives focus-trap and a11y for free.
- Tab switch is local state. Each section manages its own form state; switching
  tabs preserves in-progress input while the drawer stays open.
- Submit calls the matching mutation. On success: toast/confirmation, clear the
  field, and keep the drawer open for repeated capture (close is explicit via
  Discard / Escape / the X). On error, surface `DataClientError.message` inline.
- The prototype's "Auto-saving…" note on Quick Note is aspirational; v1 uses an
  explicit Ingest action, no autosave.

## Out of scope (v1)

- Autosave / draft persistence for the Quick Note.
- The stream-setup prototype's dedicated Streams page and "System Entropy
  Monitor" visualization.
- New connector types beyond what the backend already accepts.
- Secret-bearing connector setup (IMAP/GitHub/Jira credentials) inside the
  drawer — those stay in CLI/Settings; the drawer links out.

## Suggested build order

1. Add the three `useIngest*` hooks and verify against the mock client.
2. Add the right-anchored drawer wrapper (`ui/sheet.tsx` or dialog variant).
3. Build `CommandCenter.tsx` shell with tabs and footer; wire open/close in
   `AppShell` + the LeftRail button + shortcut.
4. Implement the four sections, each wired to its mutation.
5. Polish: animations, error/empty states, file-type/size validation, toasts.
6. Manual pass against both mock and live API.

## Open questions

- Keyboard shortcut choice for opening the drawer (proposing `c`).
- Whether ingest should optimistically jump the user to the new item in the inbox,
  or just confirm in-place (plan assumes confirm-in-place).

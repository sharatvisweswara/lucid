# UI design: foundations

## Status

**Superseded — kept for context.** This was the Milestone 4 planning doc. The work is
built; the durable design now lives in `docs/architecture/web-ui.md` (system design)
and `docs/guides/api.md` (routes and run instructions). Read those for current state;
this records the original thinking.

Design for Milestone 4 (Exploration UX). This settles the cross-cutting pieces of
the interface: platform direction, the mental model, the design system, and the
pages and panels. It's deliberately above implementation detail; component-level
specs come when build starts.

## Decisions

| Area | Decision | Reasoning |
|---|---|---|
| Platform | Local web app, served by the Python backend | Cross-platform, fastest to build, no packaging friction. Can be wrapped in Tauri later for a native shell. Native (SwiftUI) reserved for when deep OS integration matters. The design system stays platform-agnostic regardless. |
| Mental model | Inbox-first | The day-to-day job is processing incoming stream activity, like a mail client. Search is a tool you invoke, not the landing. Graph is on-demand exploration. |
| Layout | Three-pane dense | Nav, list, and detail side by side. Suits scanning and keyboard-driven work across many items. |

## Design system

At this stage the design system is three things: tokens, a component inventory,
and interaction patterns. Aesthetic direction is an information-dense,
reading-first, keyboard-driven tool. Neutral palette with one accent, strong
typographic hierarchy, monospace for ids and code, light and dark. Reference
points: Linear (density, keyboard), Readwise Reader and a good mail client
(reading and triage), Obsidian (linking).

### Tokens

- Color: neutral grayscale ramp plus one accent, in light and dark. A small set
  of semantic colors for status (processing, failed) and for triage labels.
- A source-type color and icon for each kind (document, url, note, email, RSS,
  calendar, GitHub, Jira), so mixed lists stay scannable.
- A link-type color/icon mapping (same-topic, supports, contradicts, references,
  reply-to, GitHub-Jira reference).
- Type scale, spacing scale, radius, and elevation.

### Web stack

React + TypeScript + Vite, Tailwind for tokens, Radix primitives via shadcn/ui
for accessible headless components, TanStack Query for backend data, and a
virtualized list for the feed. This maps cleanly to design tokens and dense
keyboard interfaces. Svelte is a viable lighter alternative if preferred.

## App shell

A consistent three-region shell across pages:

- **Left rail**: primary nav in priority order (Inbox, Ask, Library, Graph,
  Settings), with stream filters, saved views, and collections below.
- **Center**: a list that changes by context (the feed, library items, results,
  entity lists).
- **Right**: a detail pane for the selected item or entity.
- **Global**: a Cmd-K command palette for search, ask, and navigation, plus a top
  bar showing the active query or filter.

```
┌─────┬─────────────┬──────────────┐
│ Inbx│ Feed        │ Detail       │
│ Ask │ ▸ item …    │ Title        │
│ Lib │ ▸ item …    │ Summary      │
│ Grph│ ▸ item …    │ Takeaways    │
│ Set │ ▸ item …    │ Entities ◦◦◦ │
│     │ ▸ item …    │ Related →    │
└─────┴─────────────┴──────────────┘
          Cmd-K palette
```

## Pages

### 1. Inbox (home)

The page you live in. A reverse-chronological feed of incoming stream activity,
processed like mail.

- **Center feed**: one row per item with source-type icon, title, origin (sender,
  repo, or feed), snippet, time, unread state, and triage badges (urgent,
  needs-reply, promotional). A segment control switches All / per-stream /
  Quarantine review.
- **Right detail**: summary and takeaways, reader content, source metadata, entity
  chips, typed related-items, and an action bar. Normal items offer archive/handle
  and open-source; quarantined items offer admit/reject with reason selection. The
  deferred review loop lives here as the Quarantine segment.

### 2. Ask

Search and source-backed answers, reached from the rail or Cmd-K.

- A query box with a toggle between answer (cited) and results (ranked list).
- Results reuse the three-pane shell: results in the center, the selected result's
  detail on the right.
- Every answer shows its citations; clicking one opens the item at the matching
  chunk.

### 3. Library

The full corpus, for deliberate browsing rather than triage.

- **Filters** (left of center or as a panel): source type, date, entity, status,
  collection.
- **List**: all ingested items, including manually added documents, URLs, and
  notes, which land here rather than the inbox.
- **Detail**: the shared item detail pane.

### 4. Item detail (shared pane)

Used by Inbox, Ask, and Library. Contents:

- Provenance and source metadata.
- Summary and key takeaways.
- Reader view of the normalized content.
- Clickable entity chips.
- Typed related-items, each showing its link type and evidence.
- Triage controls when the item is a stream item.
- Status when the item is still processing or failed.

### 5. Graph / Entity

On-demand exploration of connections.

- An entity page: the entity's mentions across sources, its connected entities,
  and the documents that reference it.
- An optional visual graph of entities and typed links.
- A timeline view across source types.

### 6. Settings / Sources

- Add content (file, URL, note).
- Manage subscriptions and their keyring credentials, poll status, and failures.
- Processing status and the failed-item queue.
- App config (model names, base URLs, poll intervals) is env-only; not editable in the UI.

## Inbox specifics

- **Scope**: the inbox shows stream items and the quarantine queue only. Manually
  added documents, URLs, and notes go to Library, since they're added
  deliberately and need no triage.
- **Handled state**: items move unread → read → archived, separate from the triage
  disposition. Triage decides library admission; the inbox state lets the user
  clear down what they've processed, so the inbox can reach empty.
- **Grouping**: a unified reverse-chronological feed by default, with a toggle to
  group by stream and collapse threads (email chains, repeated PR updates). Saved
  views cover per-project or per-stream focus.
- **Keyboard**: j/k to move, Enter to open, e to archive, a/r to admit/reject,
  / or Cmd-K to search.

## Cross-cutting patterns

These recur because they're tied to the product, not the page.

- **Provenance and citations** everywhere. Answers and results cite their sources;
  clicking a citation opens the item at the matching chunk.
- **Entity chips** are clickable and jump to the entity page.
- **Typed links** render with their type and evidence, color- and icon-coded.
- **Status** is visible: processing and failed items are marked; streams show
  last-poll time and failures.
- **Source-type identity**: each kind has a consistent icon and color so mixed
  lists stay scannable.
- **Triage review** has a dedicated home in the Inbox quarantine segment, with
  reason selection feeding the (deferred) feedback loop.

## Out of scope for now

- Native packaging (Tauri/SwiftUI). Build the local web app first.
- The visual graph rendering can follow the entity pages; entity-centric
  navigation comes before force-directed visualization.
- Multi-user, theming beyond light/dark, and mobile layouts.

## Relationship to other docs

This depends on the corpus and stream model in
`docs/architecture/personal-streams.md`, the triage dispositions and review loop
in `docs/plans/stream-triage.md`, and the mutable-item sources in
`docs/plans/dev-streams.md`. The Inbox quarantine segment and the triage badges
are the user-facing surface of those designs.
</content>

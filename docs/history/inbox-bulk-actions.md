# Inbox bulk actions — implementation plan

## Status

Implemented and verified on 2026-08-04.

The approved P0 scope shipped: keyboard `x` marking, Shift-click visible-range
selection, atomic batch archive/restore contracts, batch undo, accessible
selection state, and deterministic end-to-end coverage of the inbox triage
loop. The explicit non-goals remain deferred.

## User outcome

A user can inspect an inbox item, mark a contiguous set with the keyboard or
pointer, and archive all marked active items in one explicit action. In the
Archive view, the same selection interaction restores marked items. This lets a
user clear a routine batch without repeating a network mutation for every row
while preserving the existing binary handled-state model and its undo safety
net.

## Scope

- Multi-select is local to the Inbox or Archive list; it does not put a set of
  ids in the URL. The existing URL-backed `selectedId` remains the focused item
  displayed in the detail pane.
- `x` toggles the focused row in the action selection and establishes the range
  anchor. Shift-click selects the inclusive visible range from that anchor to
  the clicked row. A normal click only changes the focused/detail item.
- A visible bulk-action bar reports the selected count and offers **Archive** in
  the active Inbox and **Restore** in Archive. `e` performs that current
  action for the marked set; when nothing is marked it retains today’s
  single-focused-item behavior.
- Add a dedicated batch archive/unarchive API, matching mock and HTTP data
  clients and React Query mutations. The server validates every requested id
  and applies the state transition atomically, returning the affected ids.
- Clear selections that leave the current filtered visible list, prevent a
  second submit while a batch is pending, invalidate inbox queries once per
  completed batch, and move detail focus to a surviving adjacent row after an
  active-inbox archive.
- Reuse `UndoToast` for one batch-level undo. Undo uses the inverse batch
  operation and reports any failure instead of silently restoring only part of
  a set.
- Extend `task e2e`’s deterministic seeded-inbox flow to cover inspect →
  multi-select → archive → undo/restore with browser assertions and a saved
  screenshot.

## Non-goals

- Reclassifying, relabeling, admitting, or rejecting selected items. The current
  Inbox contains indexed documents while quarantine actions operate on ledger
  ids; no existing API defines “re-triage” for a document. That is a separate
  product and backend contract decision.
- Bulk actions in Quarantine, Library, search results, or the command palette.
- Select-all across pagination, filters, streams, or server-side result sets.
  Selection is only among rows currently rendered by the active Inbox query.
- New disposition states, snooze, read/unread state, or changes to stream
  admission policy.
- Optimistic removal or partial-success semantics. A failed batch leaves the
  visible list and selection intact so the user can retry safely.

## Current architecture and likely components

| Area | Current responsibility | Planned change |
|---|---|---|
| `web/src/hooks/useSelection.ts` | Reads/writes one URL `selectedId` for the detail pane. | Keep it for focus; add a local inbox multi-selection hook/state with ids and anchor. |
| `web/src/pages/InboxPage.tsx` | Derives `visibleItems`, handles keyboard navigation, one-item archive/undo, and renders virtualized rows. | Own selection lifecycle, row range handlers, bulk bar, batch mutation/undo, and focus reconciliation. |
| `web/src/components/inbox/InboxRow.tsx` and `DocumentRow.tsx` | Render one focus-highlighted row. | Accept separate marked/range-selection visual and accessible state without changing detail selection semantics. |
| `web/src/hooks/useKeyboardNav.ts` and `web/src/lib/keyboardShortcuts.ts` | Centralizes list shortcuts and help copy. | Add `x` mark-toggle support and document it; preserve text-field guards and existing `e` behavior. |
| `web/src/data/client.ts`, `http/client.ts`, `mock/client.ts`, `hooks.ts` | Expose one-id archive/unarchive operations and invalidate `inbox`. | Add batch contracts/implementations and batch hooks; retain one-id methods for existing callers. |
| `src/hermione/api/routers/inbox.py`, `schemas.py`, `docs/service.py` | Expose and implement one-document archive/unarchive. | Add validated batch request/response and a transactional service function that authorizes only the requested inbox transition. |
| `web/e2e/hermione.spec.ts` | Boots the real API/worker/web stack with a seeded inbox. | Exercise the core bulk triage loop and verify UI plus API-visible outcome. |

The batch endpoint should be explicit rather than firing `Promise.all` from the
browser. It gives the UI one all-or-nothing contract, avoids a partial inbox
state on a mid-batch failure, and makes the same behavior available to future
action surfaces.

## Phased TDD implementation tasks

### Phase 1 — Define and test the batch state-transition contract

1. Write API/service tests first for an empty/id-malformed request, duplicate
   ids, unknown ids, non-inbox/capture documents, active-to-archived, and
   archived-to-active transitions. Establish whether duplicate input is rejected
   or normalized (prefer normalization with a unique affected-id response).
2. Add request/response schemas and `POST /api/inbox/archive` plus
   `POST /api/inbox/unarchive` endpoints accepting `document_ids`.
3. Add a service-layer batch update in one database transaction. It must verify
   that every target is eligible for the requested transition before updating;
   otherwise return a client error and make no change.
4. Keep the current one-id endpoints and tests intact as compatibility paths.

### Phase 2 — Extend the typed client seam

1. Add contract tests for `DataClient` batch methods in mock mode, including
   atomic failure behavior and exact affected ids.
2. Implement mock behavior and HTTP requests, then add React Query batch hooks
   that invalidate every Inbox segment/filter query after success.
3. Test that a batch failure surfaces to the page without clearing the local
   selection or issuing a follow-up inverse mutation.

### Phase 3 — Build selection and action UI from focused unit tests

1. Start with pure selection helpers/tests: toggle, inclusive visible-range
   calculation, anchor reset when a filtered list changes, and next-focus after
   a removed range.
2. Add a local `useInboxMultiSelection` hook. Keep `useSelectedId` unchanged
   for URL/detail behavior; do not encode a potentially large, stale selection
   in router search state.
3. Add row marked-state affordance with `aria-selected`/descriptive labels,
   pointer shift-range handling, and the `x` shortcut. Verify keyboard shortcuts
   remain inactive in inputs and do not conflict with the global `x` behavior
   (there is none today).
4. Add the bulk bar and wire `e`, buttons, pending/disabled state, and a single
   batch UndoToast. Test active Inbox archive and Archive restore separately.
5. Reconcile selection after query refresh: retain only still-visible ids, clear
   the anchor when it is gone, and select the nearest surviving active row after
   an archive batch.

### Phase 4 — Validate the real product loop

1. Add deterministic e2e seed data with at least two active inbox items in the
   same current view; retain the existing single seeded item where other checks
   rely on it.
2. In `web/e2e/hermione.spec.ts`, connect to the backend, inspect one seeded
   item in the detail pane, press `x`, Shift-click a second row, assert the
   count/action bar, archive, and assert both rows leave Inbox.
3. Press Undo (or use the Undo button), assert both rows return, then archive
   again and verify the Archive view displays both. Save a named screenshot at
   the multi-select state.
4. Run targeted backend and frontend tests, then `task e2e`; inspect its saved
   screenshots and report any environment-only limitation separately.

## Acceptance criteria

- The user can focus one Inbox row for detail inspection without implicitly
  marking it for a bulk action.
- `x` marks/unmarks the focused row, and Shift-click selects the inclusive,
  currently visible range from the selection anchor.
- The bulk bar announces the exact selected count and exposes only the valid
  current state transition: Archive for active Inbox and Restore for Archive.
- One confirmed action changes every selected eligible item, removes/restores it
  in the active query, clears stale selection, and does not permit double submit.
- The batch operation is atomic: unknown or ineligible ids produce no partial
  transition. One-id archive/unarchive behavior remains regression-tested.
- Undo reverses the entire successful batch; failure is visible and never
  represented as a successful restore.
- Keyboard help and the inline Inbox shortcut legend accurately describe `x`,
  Shift-click, and `e`.
- The deterministic inbox triage e2e flow proves inspect → multi-select →
  archive → undo/restore against the real API, worker, and web UI.

## Validation

- Backend: focused API/service tests for the batch endpoints and transaction
  semantics, plus existing inbox archive/unarchive tests.
- Frontend: Vitest tests for pure selection helpers, hook/component interaction,
  client contracts, and keyboard guard behavior; run `npm test` and `npm run
  build` from `web/`.
- End to end: run `task e2e`. Confirm the new multi-select screenshot and that
  the database/API reflects both archive and restore states at each assertion.
- Final regression: run the repository’s applicable `task check` once the
  focused suites pass.

## Risks and mitigations

| Risk | Mitigation |
|---|---|
| Detail focus and action selection drift apart. | Keep their state deliberately separate: `selectedId` is focus/URL; bulk ids are local action state, with focused-unit tests for reconciliation. |
| Virtualization obscures a range endpoint or stale row state. | Compute ranges from `visibleItems`, use document ids as stable keys, and test with a list longer than the viewport in the UI suite. |
| A browser-side loop leaves a partial archive when one request fails. | Use a server-side atomic batch endpoint and make the UI act only on its confirmed affected-id response. |
| Undo overlaps a new action or query refresh. | Disable repeat action while pending, bind toast undo to the exact immutable id set, and clear only ids no longer visible after refresh. |
| “Re-triage” is interpreted as a bulk destructive decision. | Do not ship it under this plan; resolve its meaning and ledger/document boundary in a separately approved plan. |
| E2E becomes flaky around asynchronous processing. | Use already-ready deterministic seeded inbox documents and poll/assert API-visible state rather than timing arbitrary UI delays. |

## Planned commit and merge sequence

1. `test(inbox): specify atomic bulk archive transitions` — backend tests and
   schemas only, reviewed before the endpoint implementation.
2. `feat(inbox): add atomic bulk archive API` — service/router implementation
   with focused backend validation.
3. `test(web): cover inbox range selection` — selection/client/UI tests before
   interactive behavior.
4. `feat(inbox): add multi-select archive and restore` — typed client, hooks,
   UI, keyboard help, and Undo integration.
5. `test(e2e): cover inbox bulk triage loop` — real-stack e2e seed/flow and
   screenshot assertion.
6. Review the combined branch, run the validation matrix above, update this plan
   with outcomes, then merge through the normal reviewed path. Do not merge this
   planning commit as feature implementation approval.

## Review decision

Approve this P0 as **multi-select bulk archive in Inbox plus bulk restore in
Archive**, with “re-triage” explicitly deferred because the product has no
defined document-level re-triage operation or batch contract. If product instead
wants bulk admit/reject/relabel/reclassification, choose the exact operation,
target (document versus triage-ledger item), undo policy, and server contract in
a follow-up plan before implementation begins.

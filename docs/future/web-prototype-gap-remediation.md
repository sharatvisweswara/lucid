# Web App vs Prototype Gap Analysis and Remediation Plan

## Status

Parked. This proposal predates substantial shell, theme, Command Center, and
Inbox work. Re-audit the current UI against the prototype before reactivating
any gap; do not treat the inventory below as an active implementation backlog.

## Goal

Close the gaps between the shipped web UI and the original prototype in `stitch_interface_style_explorer/`, covering both layout behavior and visual styling.

## Reference Artifacts

- Prototype spec: `stitch_interface_style_explorer/DESIGN.md`
- Prototype markup: `stitch_interface_style_explorer/code.html`
- Prototype screenshot: `stitch_interface_style_explorer/screen.png`
- Current shell/layout: `web/src/components/shell/AppShell.tsx`, `web/src/components/shell/LeftRail.tsx`, `web/src/components/shell/TopBar.tsx`
- Current inbox/list/detail: `web/src/pages/InboxPage.tsx`, `web/src/components/inbox/InboxRow.tsx`, `web/src/components/detail/ItemDetailPane.tsx`
- Current design tokens/components: `web/src/index.css`, `web/src/components/ui/*.tsx`

## Scope and Assumptions

- Primary comparison target is the Inbox experience shown in the prototype (shell + list + detail + overlays).
- This plan does **not** add new product behavior beyond what the prototype demonstrates; it aligns structure and presentation.
- Existing functional features (resizable panes, dark mode, extra metadata, additional pages) remain unless explicitly called out for visual parity.

## Gap Inventory

### 1) Shell layout hierarchy mismatch (major)

**Prototype**
- Left rail is full-height and independent.
- Top bar belongs to workspace area only (not over rail).
- Main workspace is strict two-pane content area: fixed list column + fluid detail (`stitch_interface_style_explorer/code.html:205-233`).

**Current**
- Global top bar spans entire app width (`web/src/components/shell/AppShell.tsx:125-126`, `web/src/components/shell/TopBar.tsx:17`).
- Content children fill a flexible center pane; list width is not structurally fixed to prototype model (`web/src/components/shell/AppShell.tsx:140-142`, `web/src/pages/InboxPage.tsx:181-194`).

**Gap**
- Core information architecture differs; visual rhythm and column proportions diverge from prototype.

---

### 2) Top bar content mismatch (major)

**Prototype**
- Contains workspace title + sub-nav tabs (Focus/Archive/Trash), search field, Execute CTA, and quick icons (`stitch_interface_style_explorer/code.html:208-227`).

**Current**
- Shows page title, stream-failure badge, theme toggle, and command trigger (`web/src/components/shell/TopBar.tsx:17-43`).

**Gap**
- Missing prototype controls and hierarchy; current controls introduce non-prototype affordances and omit primary ones.

---

### 3) Left rail footer and utility area mismatch (major)

**Prototype**
- Footer includes Help row + profile chip + CMD+K pill (`stitch_interface_style_explorer/code.html:192-203`).

**Current**
- Footer has collapse button only (`web/src/components/shell/LeftRail.tsx:129-140`).

**Gap**
- Utility/navigation affordances and visual anchor at bottom are absent.

---

### 4) Navigation styling and iconography mismatch (major)

**Prototype**
- Material Symbols icons; active nav with burgundy inset marker and heavier editorial contrast (`stitch_interface_style_explorer/code.html:143-162`, `28-30`).

**Current**
- Lucide icons + different glyph geometry (`web/src/components/shell/LeftRail.tsx:2-11`, `89`).
- Active treatment exists but typography/weight differs from prototype emphasis (`web/src/components/shell/LeftRail.tsx:81-85`, `web/src/index.css:242-248`).

**Gap**
- Navigation does not visually read like the prototype system.

---

### 5) Stream filters and state controls are in different places (major)

**Prototype**
- Stream list with per-stream count in rail (`stitch_interface_style_explorer/code.html:164-189`).
- Inbox state tabs in top bar (Focus/Archive/Trash) and an additional list-scoped All/Streams segmented control (`stitch_interface_style_explorer/code.html:212-215`, `233-238`).

**Current**
- Active/Archived tabs and stream chips live together above list (`web/src/pages/InboxPage.tsx:108-139`).
- Rail stream list has no count badges (`web/src/components/shell/LeftRail.tsx:102-124`).

**Gap**
- Control taxonomy and placement differs; users cannot scan/operate the same way as prototype.

---

### 6) List pane structure and row composition mismatch (major)

**Prototype**
- List pane fixed 400px (`stitch_interface_style_explorer/code.html:232`).
- Row hierarchy: source meta microline + prominent serif title + body snippet + compact chips (`stitch_interface_style_explorer/code.html:242-255`).

**Current**
- List area is flexible (`web/src/pages/InboxPage.tsx:181-194`).
- Row starts with source icon + title, lighter metadata hierarchy, different spacing scale (`web/src/components/inbox/InboxRow.tsx:36-69`).

**Gap**
- Density, reading order, and typographic contrast are materially different.

---

### 7) Detail-pane action model mismatch (major)

**Prototype**
- Action bar at top of detail pane: Archive / Admit / Reject + utility icons (`stitch_interface_style_explorer/code.html:286-309`).

**Current**
- Actions are mostly in sticky bottom bar and vary by mode (`web/src/components/detail/ItemDetailPane.tsx:430-469`).

**Gap**
- Interaction affordances are in the wrong location and with different visual priority.

---

### 8) Detail content styling mismatch (major)

**Prototype**
- Editorial hero title, author card, stylized “Automated Intelligence” card, high-contrast section heading dividers, and refined prose rhythm (`stitch_interface_style_explorer/code.html:312-371`).

**Current**
- Similar information exists but with different composition: collapsible Reader/Metadata sections, less pronounced editorial treatment (`web/src/components/detail/ItemDetailPane.tsx:237-427`).

**Gap**
- Content tone/feel is not aligned with prototype’s “minimal tactile editorial” presentation.

---

### 9) Component tokens and shape system drift (medium)

**Prototype**
- Explicit rounded scale and spacing cadence in Tailwind config and DESIGN (`stitch_interface_style_explorer/code.html:93-110`, `DESIGN.md`).

**Current**
- Token set is close but component defaults diverge (button/tab radius, sizes, and weight behavior) (`web/src/components/ui/button.tsx:6-25`, `web/src/components/ui/tabs.tsx:14-31`).

**Gap**
- System-level “paper” look is approximated but inconsistent at control level.

---

### 10) Command palette visual treatment mismatch (medium)

**Prototype**
- Palette appears as top-offset sheet with quick actions styling (`stitch_interface_style_explorer/code.html:414-439`).

**Current**
- Modal is centered with close affordance and different item shape (`web/src/components/shell/CommandPalette.tsx:36-99`, `web/src/components/ui/dialog.tsx:17-30`).

**Gap**
- Overlay style language differs from prototype.

---

### 11) Typography role mismatch in list rows and metadata (medium)

**Prototype**
- Serif-forward for content headlines/body, DM Sans for micro labels, stronger uppercase tracking cues (`stitch_interface_style_explorer/code.html:246-267`, `334-355`).

**Current**
- Labels are often used where serif narrative text is expected in prototype list composition (`web/src/components/inbox/InboxRow.tsx:39-53`).

**Gap**
- Editorial hierarchy flattens; lower scanability.

---

### 12) Route label consistency issue (minor)

**Current inconsistency**
- Left rail “Graph” points to `/entities` (`web/src/components/shell/LeftRail.tsx:20`, `78-80`), while command palette “Graph” points to `/graph` (`web/src/components/shell/CommandPalette.tsx:22`).

**Gap**
- Navigation meaning is ambiguous and breaks parity with prototype’s single graph destination concept.

## Prioritized Remediation Plan

## Phase 1 — Structural parity (highest priority)

1. Refactor shell composition so:
   - Left rail remains full height.
   - Workspace top bar is scoped to center/right workspace (not full-width global).
   - Inbox workspace enforces fixed list width (~400px) + fluid detail pane.
2. Re-home view/state controls to prototype locations:
   - Focus/Archive/Trash (or mapped equivalents) in top bar.
   - Keep All/Streams segmented control in list header area.
   - Move/remove duplicated controls currently at list top.
3. Align detail action bar to top-of-detail with prototype button order and icon slots.

**Exit criteria**
- DOM structure mirrors prototype layout regions one-to-one.
- Column proportions and sticky behavior match screenshot at desktop width.

## Phase 2 — Navigation + rail parity

1. Update left rail top branding block and nav item treatment to match prototype hierarchy.
2. Implement rail footer utility stack (Help + profile/CMDK treatment).
3. Add stream counts in rail and align stream-row typography/dot markers.
4. Resolve Graph route labeling/path consistency.

**Exit criteria**
- Left rail can be visually diffed against prototype with only data-content differences.

## Phase 3 — List row styling parity

1. Rebuild `InboxRow` structure to prototype order:
   - source microline + time
   - serif headline
   - muted snippet
   - triage/status chips
2. Tune spacing, font roles, and chip styling to prototype token cadence.
3. Ensure selected/hover states replicate prototype contrast and marker behavior.

**Exit criteria**
- Three representative rows (selected, default, muted) match prototype rhythm and hierarchy.

## Phase 4 — Detail content parity

1. Recompose detail header with prototype metadata pill, hero title scale, and author/context card slot.
2. Restyle “Automated Intelligence” block and section separators.
3. Align entities/related lists to prototype card/chip forms while preserving existing data wiring.
4. Keep extra metadata controls behind collapsibles only if they do not dilute primary prototype reading flow.

**Exit criteria**
- Initial fold of detail pane (top through first content section) visually matches prototype.

## Phase 5 — Shared component token normalization

1. Audit and adjust `Button`, `Tabs`, `Badge`, dialog surfaces, and input primitives to prototype radii/weights.
2. Remove component-level drifts that cause repeated micro-mismatches.
3. Keep CSS tokens centralized in `index.css`; avoid per-component ad hoc values unless justified.

**Exit criteria**
- No repeated “off-by-style” deviations in controls used across shell/list/detail.

## Phase 6 — Overlay and polish parity

1. Restyle command palette positioning and card treatment toward prototype top-offset sheet.
2. Verify scrollbar, border, blur, and tonal layering match paper aesthetic in both normal and dense states.
3. Run final visual QA pass on 1440px and 1280px widths.

**Exit criteria**
- Command palette and overlays feel consistent with prototype language.

## Delivery Sequence and Work Breakdown

1. **Foundation pass**: shell/topbar/rail zones (Phases 1–2).
2. **Content pass**: inbox rows + detail pane (Phases 3–4).
3. **System pass**: shared UI primitives + overlays (Phases 5–6).
4. **Regression pass**: keyboard navigation, selection, archive/reject flows, responsive behavior.

## QA and Validation Plan

- Create side-by-side screenshot comparisons for these checkpoints:
  - Rail + top bar
  - List pane (selected/unselected rows)
  - Detail pane (header + AI block + section heading)
  - Command palette
- Validate interaction parity:
  - selection highlight behavior
  - top action visibility
  - sticky headers/toolbars
  - stream/state control discoverability
- Confirm no functional regressions in:
  - navigation routes
  - keyboard shortcuts
  - archive/reprocess/delete actions

## Risks and Mitigations

- **Risk:** Overfitting prototype could hide useful current features.
  - **Mitigation:** Preserve behavior, but re-present controls in prototype visual hierarchy.
- **Risk:** Token drift persists if fixed only at page level.
  - **Mitigation:** Normalize shared component primitives first when repeated mismatch appears.
- **Risk:** Responsive breakpoints diverge after structural changes.
  - **Mitigation:** Validate at 1280/1440 and narrow desktop breakpoint before final signoff.

## Definition of Done

- Inbox shell/list/detail visually and structurally match the prototype design language.
- Layout control placement aligns with prototype zones.
- Typography, spacing, chips, and action bars conform to Paper Foundation aesthetic.
- Gaps listed in this document are closed or explicitly deferred with rationale.

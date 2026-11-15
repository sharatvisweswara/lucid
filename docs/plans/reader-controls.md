# Reader Controls — Implementation Plan

## Status

**Implemented in `1f5b2f9` (2026-08-20); final acceptance review remains.**
Reader font size, width, and spacing controls, versioned preferences, Settings,
and responsive reader integration exist. Focused tests and browser assertions
cover the implemented path. Finish the manual visual/accessibility and remaining
acceptance matrix before marking the plan complete and moving it to history.

### Original planning baseline

This frontend scope adds personal reading geometry to the existing themes.
Task reference: `9a71002e`; original baseline: `0f83b92`.

## Goal

Let the single local user choose a comfortable font size, readable line
measure, and prose density for long `normalized_content`. The choices live in
Settings, apply consistently to the shared reader used by Inbox, Library, and
Intelligence, and survive reloads without changing document data.

## Current state

- `SettingsPage` has an `appearance` tab whose visible label is **Theme**. It
  renders the typed themes from `BUILTIN_THEMES` and persists the active light
  and dark theme through `useTheme`.
- The theme registry owns palette, font-stack, radius, shadow, and shell style
  tokens. The runtime installs these as root CSS variables before React mounts.
  It does not model user-specific reading geometry.
- `ItemDetailPane` is shared by Inbox, Library, and Intelligence. It renders the
  document title, processing state, intelligence summary, `normalized_content`,
  entities, and related documents in one article.
- Only `normalized_content` is the long-form reader. It is passed to
  `MarkdownContent` with a fixed `max-w-[70ch] text-body-lg`; generic markdown
  also fixes paragraph line height and block spacing.
- The physical detail column is independently draggable from 320–720 px and its
  exact pixel width is already stored under `hermione-detail-width`. That is a
  shell-layout preference, not a reading-measure preference.
- Library has an unrelated Comfortable/Compact row-density preference under
  `hermione-library-density`. It must remain independent.
- Below 820 px the left rail collapses, but the detail column still uses its
  stored pixel width. There is no dedicated mobile reader layout or mobile e2e
  project today. Settings navigation and theme cards already collapse into
  narrow layouts through Tailwind breakpoints.
- Existing reader tests cover actions, find, heading anchors, and citation
  behavior. Theme tests cover registry/schema/runtime/persistence and contrast.
  The main Playwright flow exercises the detail pane only at 1440×1100.

## Product decisions

### Smallest cohesive control set

Expose exactly three reader preferences:

| Setting | Choices | Default | Meaning |
|---|---|---|---|
| Font size | Small, Standard, Large | Standard | Base size of normalized article prose: 15 px, 16 px, or 18 px. |
| Text width | Narrow, Standard, Wide | Standard | Maximum line measure: 52ch, 70ch, or 80ch. It never forces the detail pane wider. |
| Spacing | Compact, Comfortable, Relaxed | Comfortable | Prose line height and vertical block rhythm: 1.45, 1.625, or 1.8, with proportional paragraph/list/blockquote spacing. |

The defaults preserve the current effective body size, approximately 70ch
measure, and relaxed Tailwind paragraph leading. Shipping the feature must not
silently restyle existing readers that have no stored preference.

Use the UI labels **Font size**, **Text width**, and **Spacing**. Do not call the
last control simply “Density”: Hermione already uses that word for Library row
density, and the two settings have different scope.

### Relationship to themes

Reader preferences are user overrides layered on top of a theme, not additional
theme tokens:

- Themes continue to own display/body/label/mono font families and colors.
- Reader font size, measure, line height, and block rhythm live in a separate
  typed preference module.
- Changing a theme preserves reader preferences; changing reader preferences
  preserves the selected light/dark themes.
- Do not add the three choice axes to every `ThemeDefinition`. Doing so would
  multiply identical values across all built-in themes and couple a personal
  preference to palette authoring.

Keep the existing `appearance` URL tab. Change its visible Settings navigation
label from **Theme** to **Appearance**, retain the current Theme section, and add
a separate **Reader** section below it with its own reset action.

### Scope

The preference is global to this browser profile and applies to every document,
not to one document, source kind, route, stream, or theme. In the UI it applies
only to the markdown produced from `doc.normalized_content` under **Full
Article**, including its paragraphs, lists, blockquotes, tables, preformatted
content, inline code, and embedded markdown headings.

It must not alter:

- the detail toolbar, document title, provenance, or processing state;
- the Automated Intelligence summary;
- the **Full Article** section heading;
- entity chips or related-intelligence cards;
- Ask/Search/Chat answer markdown elsewhere;
- list rows, Library row density, Settings text, or shell geometry.

Find marks and citation flashes remain descendants of normalized content and
must inherit its typography without losing their existing highlight behavior or
heading anchors.

### Persistence and versioning

Add one key rather than three unrelated keys:

```json
{
  "version": 1,
  "values": {
    "fontSize": "standard",
    "textWidth": "standard",
    "spacing": "comfortable"
  }
}
```

- Storage key: `hermione-reader-preferences`.
- Export the key, current version, enum-like union types, defaults, parser,
  reader, and writer from one pure module.
- A valid v1 envelope is sanitized field by field: retain recognized values and
  replace an absent/invalid field with that field’s default.
- Malformed JSON, a non-object payload, or an unknown version resolves to the
  complete defaults. Do not guess at future schema shapes.
- A write always emits a complete current-version envelope. The Reset action
  writes the complete defaults, so subscribers update immediately and behavior
  is deterministic across tabs.
- Treat local storage as optional. Read, parse, quota, and security failures
  must leave the current session usable with in-memory/default values.
- Notify subscribers with a private same-document event after a successful or
  attempted local update, and subscribe to the browser `storage` event for
  changes from another tab/window. This matches the robust saved-Inbox-view
  pattern and avoids Settings and an already-mounted reader drifting apart.
- No migration from `hermione-library-density`, theme keys, or
  `hermione-detail-width`: none represents the same preference.

### Runtime and CSS application

Implement a small `useReaderPreferences` external-store hook over the pure
persistence module. Its public surface should expose the current complete
preference object, a typed field update, and reset. Keep DOM application local
to the reader; unlike theme selection, these settings do not need root mutation
before the first React render.

Stamp the normalized-content wrapper with stable value attributes, for example:

```html
<section data-reader-content data-reader-font-size="standard"
         data-reader-text-width="standard"
         data-reader-spacing="comfortable">
```

Use reader-scoped CSS variables/utilities to map the values to font size,
measure, leading, and block gaps. Avoid constructing arbitrary Tailwind class
names at runtime, since the build cannot reliably discover them. Keep selectors
under `[data-reader-content]` so generic `MarkdownContent` remains unchanged.

The size control changes the normalized prose scale. Embedded headings keep a
clear relative hierarchy, while code and tables remain legible and pre/table
overflow scrolls inside the reader rather than widening the detail pane. The
spacing control must override the existing `leading-relaxed` and prose margins
within this scope; otherwise the setting would appear selected but have no
effect because of CSS specificity.

Text width is the maximum line measure, not the physical detail-column width.
On desktop, the existing drag handle, 320–720 px constraints, and
`hermione-detail-width` persistence stay untouched. The content always clamps
to the available pane width. A responsive width override is required below the
existing shell breakpoint, as described next; it must not overwrite the stored
desktop pixel width.

### Mobile and narrow-pane behavior

The current shrink-disabled 480 px detail `<aside>` overflows a 390 px viewport,
so reader-only `max-width` rules cannot make the phone case usable. Include one
targeted shell adaptation rather than claiming CSS inside the reader can solve
its containing geometry:

- Below the existing 820 px `veryNarrow` threshold, selecting a document makes
  the detail pane take over `width: 100%` of the shell content region (the area
  beside the already-collapsed rail). Hide the detail resize handle and collapse
  or hide the center pane while this takeover is active. Do not apply the stored
  320–720 px detail width at this breakpoint.
- Add a visible, keyboard-accessible **Back to list** control to the detail
  toolbar in takeover mode. It clears the existing URL-backed selection through
  `setSelected(null)`, matching Escape behavior, and restores the center pane.
- Crossing back to 820 px or wider restores the stored desktop detail width and
  resizer. Entering or leaving takeover mode must not rewrite
  `hermione-detail-width`.
- Below the existing `sm` breakpoint (640 px), all text-width choices resolve
  to `max-width: 100%`; chosen font size and spacing still apply. This prevents
  Narrow from producing an unnecessarily thin column and makes the usable shell
  content region the sole measure constraint.
- At and above 640 px, Narrow/Standard/Wide act as maximums and still shrink to
  fit any narrower detail pane. No horizontal page scroll is permitted.
- Reduce the existing reader article padding on narrow viewports before its
  current `md:p-12` desktop padding. This is layout compensation, not a fourth
  preference.
- Settings preference choices stack to one column on narrow screens; each label
  remains a comfortably tappable native control with a visible focus indicator.
- Do not otherwise change the rail, top bar, or selected-document URL contract.
  Record a separate responsive-shell task if drawer navigation or a dedicated
  mobile route model is required. This plan owns only the narrow selected-detail
  takeover necessary to make its 390 px reader assertions honest; it does not
  give the whole application a new mobile information architecture.

## Settings interaction and accessibility

Render each preference as a native `fieldset` with a visible `legend` and three
radio inputs. The label should contain both the friendly name and a brief
effect description (for example, “Narrow — shorter lines”). Prefer native radio
semantics over hand-built button roles.

Requirements:

- Tab reaches each group; arrow keys change the choice within the group.
- Checked state is available programmatically and is not communicated by color
  alone.
- Focus remains visible in every built-in theme.
- The Reader reset is disabled when all values equal defaults and has an
  unambiguous accessible name such as **Reset reader settings**.
- Updating or resetting is immediate and requires no Save button or toast.
- Choice labels do not promise a physical pixel width; the setting is a readable
  line measure that clamps to available space.
- At browser zoom up to 200%, controls reflow without clipped labels or
  horizontal document scrolling.
- Existing reduced-motion behavior continues to cover any control transition;
  do not add animated font or width interpolation.

## Proposed file-level change map

Names may move to match nearby conventions, but keep these responsibilities
separate:

- Add `web/src/reader/readerPreferences.ts`: types, defaults, v1 parsing,
  storage guards, persistence, and subscription events.
- Add `web/src/reader/readerPreferences.test.ts`: pure persistence and version
  behavior.
- Add `web/src/hooks/useReaderPreferences.ts` and a focused hook test: shared
  live state and reset.
- Add `web/src/components/settings/ReaderSettings.tsx` and its component test:
  accessible preference controls, current values, and reset.
- Update `web/src/pages/SettingsPage.tsx`: relabel the appearance tab and mount
  Reader settings below Theme.
- Update `web/src/components/detail/ItemDetailPane.tsx`: read preferences and
  stamp/apply them only around normalized content; expose the narrow-mode Back
  to list action without changing ordinary desktop toolbar behavior.
- Update `web/src/components/detail/ItemDetailPane.test.tsx`: scope and default/
  non-default attribute coverage plus the optional Back to list action.
- Update `web/src/components/shell/AppShell.tsx` and add focused shell coverage:
  at `veryNarrow`, hide the detail resizer and let a selected detail take over
  the available content region without persisting the responsive width.
- Update `web/src/index.css`: reader-scoped mappings and narrow-layout clamping.
- Extend `web/e2e/hermione.spec.ts` or add a focused reader-preferences spec for
  real CSS, reload, theme independence, and narrow viewport coverage.

Do not change the theme type/schema/registry unless implementation reveals an
actual missing theme primitive. The current font-stack variables are sufficient.

## TDD implementation order

Each step begins red, implements only enough to turn green, then refactors while
the focused tests remain green.

1. **Preference contract and recovery.** Write pure tests for defaults, a full
   v1 round trip, per-field sanitization, malformed JSON, unknown versions,
   storage-unavailable reads/writes, and Reset’s complete envelope. Implement
   `readerPreferences.ts`.
2. **Reactive state.** Write a hook test mounting two consumers. Prove a change
   in one is visible in the other, reset restores all defaults, a same-document
   notification works, and a matching cross-tab `storage` event refreshes the
   snapshot. Implement `useReaderPreferences` without mutating the theme store.
3. **Accessible Settings controls.** Write a component test that queries the
   three groups and nine radios by accessible name, changes one value, verifies
   checked state/persistence, and verifies disabled/enabled Reset behavior.
   Implement `ReaderSettings`, then mount it in the renamed Appearance tab.
4. **Strict document scope.** Extend `ItemDetailPane.test.tsx` with normalized
   content and a mocked non-default preference. First assert the stable data
   attributes exist on the Full Article content wrapper; then assert the title,
   summary, and related regions are outside it. Implement the hook integration.
   Retain the existing find/action assertions.
5. **CSS behavior.** Add a browser-level test fixture with long paragraphs,
   headings, lists, blockquotes, inline/pre code, and a wide table. Assert
   computed font size, line height, and max width for every choice and verify
   changing one axis does not alter the other two. Implement the scoped CSS and
   remove/override the reader’s fixed `text-body-lg`, `max-w-[70ch]`, and
   `leading-relaxed` conflicts only within reader scope.
6. **Responsive behavior.** Before adjusting layout, add Playwright assertions
   at 1440 px, 820 px, 640/639 px, and a 390 px phone viewport. Prove desktop
   line measures differ when space permits; below 640 px they clamp to the same
   available width; large/relaxed remains active; code/table overflow stays
   local; and the page has no new horizontal overflow. Add focused AppShell
   coverage proving that below 820 px a selected detail hides the resizer,
   occupies 100% of the available content region, and Back to list clears
   selection; resizing back to desktop restores the exact stored pixel width.
   Implement the narrow selected-detail takeover and reader padding/clamping
   rules needed for those assertions.
7. **Integrated persistence.** In a real Settings → Library/Inbox detail flow,
   choose non-default values, open a long normalized document, reload, and
   assert both control state and computed reader styles persist. Switch light
   and dark themes and assert the reading choices remain unchanged. Reset and
   verify default computed styles and the v1 envelope.
8. **Regression pass.** Run focused tests after every step, then the complete
   web test suite, lint, HTTP and mock builds, and the existing deterministic
   e2e harness with `task e2e` from the repository root. Fix regressions without
   broadening the preference’s scope.

## Acceptance criteria

1. Settings → Appearance contains separate Theme and Reader sections; Theme
   behavior and its existing reset remain unchanged.
2. Reader offers exactly the three documented choices for font size, text
   width, and spacing, with Standard/Standard/Comfortable defaults.
3. A choice changes only normalized Full Article markdown in every shared-detail
   context (Inbox, Library, and Intelligence) and is reflected without a Save
   action.
4. The default rendering matches the current 16 px, approximately 70ch,
   comfortable-leading behavior closely enough to avoid a default visual
   regression.
5. The complete preference is stored under one v1 local-storage envelope and
   survives navigation, reload, and theme switching.
6. Invalid fields degrade independently; malformed data, unknown versions, and
   unavailable storage do not crash or leave unusable controls.
7. The preference is global per browser profile, never written to document
   metadata or URL state, and never confused with Library row density or the
   physical detail-column width.
8. Width values are real maximum line measures on desktop and clamp to the
   available content width. Below 640 px, all width choices use the full
   available reader width while size and spacing remain honored.
9. Below 820 px, a selected detail pane takes over the available shell content
   region, does not use or overwrite the stored desktop pixel width, has no page
   overflow at 390 px, and provides a visible Back to list action.
10. Reader find marks, citation anchors/flashes, links, tables, and code blocks
   remain functional; wide content scrolls locally rather than expanding the
   pane or page.
11. All three groups expose native radio semantics, visible labels, checked and
    focus states, keyboard operation, and usable reflow at narrow widths and
    200% zoom.
12. No backend/API/database, theme registry contract, production roadmap,
    document payload, or list-density behavior changes.
13. Focused tests, the full Vitest suite, lint, HTTP/mock production builds, and
    the existing Playwright regression flow pass through the repository's
    `task e2e` harness.

## Validation matrix

| Concern | Cases | Evidence |
|---|---|---|
| Defaults | No key; Reset; SSR/test snapshot | Pure preference tests + ItemDetailPane default render |
| Versioning | Valid v1; partial/invalid v1; malformed JSON; version 2/999 | Pure preference tests |
| Storage resilience | Normal round trip; denied getter/setter; quota failure; same-tab and cross-tab update | Pure tests + hook tests |
| Control semantics | Three named fieldsets; nine radios; checked state; arrows/tab; Reset state | ReaderSettings component test + keyboard browser check |
| Scope | Normalized article versus title, summary, entities, related cards, other MarkdownContent users | ItemDetailPane/component assertions |
| Content forms | Long prose, headings, lists, quote, link, inline code, pre, wide table | Browser fixture/computed-style checks |
| Reader features | Find match navigation; citation heading anchor; citation flash | Existing focused tests plus one integrated regression |
| Routes | Inbox, Library, Intelligence citation detail | Component reuse proof + representative e2e route checks |
| Themes | Default light, default dark, one additional built-in theme | Theme-switch persistence e2e; existing contrast/registry tests |
| Desktop geometry | Default 480 px pane; resized 720 px pane; Narrow/Standard/Wide | Computed width and no-overflow Playwright assertions |
| Boundaries | 820 px desktop/takeover transition; 640 and 639 px reader threshold; stored desktop width restoration | AppShell test + Playwright viewport matrix |
| Phone/zoom | 390 px viewport; selected-detail takeover and Back to list; 200% browser zoom approximation | Pane/viewport width, reflow, tappability, and horizontal-overflow checks |
| Build/regression | Vitest, ESLint, TypeScript/Vite HTTP + mock, deterministic e2e harness | Command results recorded in implementation handoff |

Recommended focused and web validation commands from `web/`:

```bash
npm run test -- readerPreferences useReaderPreferences ReaderSettings ItemDetailPane readerFind MarkdownContent
npm run test
npm run lint
npm run build
npm run build:mock
```

Run the deterministic end-to-end suite through its environment/service harness
from the repository root, not by invoking Playwright directly:

```bash
task e2e
```

## Non-goals

- Per-document, per-source, per-stream, or per-route reader preferences.
- Font-family selection, arbitrary numeric sliders, custom CSS, justification,
  dyslexia-specific fonts, or downloadable web-font management.
- An inline reader toolbar, keyboard shortcuts, command-palette actions, or
  syncing settings to a server/account.
- Replacing or versioning existing theme persistence.
- Changing the desktop detail-pane resize model or migrating
  `hermione-detail-width` to preset widths. The narrow selected-detail takeover
  is the sole physical-pane exception and never persists its responsive width.
- Changing Library Comfortable/Compact row density.
- Restyling summaries, generated intelligence answers, titles, metadata, entity
  panels, or every `MarkdownContent` instance.
- A full responsive-shell redesign, mobile drawer navigation, or a new
  list/detail routing model beyond the required narrow selected-detail takeover.
- Re-rendering original PDF/DOCX page layouts; this controls only normalized
  markdown.

## Risks and mitigations

- **Tailwind/prose specificity masks a selected setting.** Keep stable reader
  attributes, scope explicit descendant overrides beneath them, and assert real
  computed styles in Playwright instead of relying only on class snapshots.
- **Width is imperceptible in the default narrow detail pane.** Describe it as a
  maximum line measure, test it in the existing resizable 720 px pane, and do
  not fight the shell’s available width.
- **Preference stores leak state between tests.** Provide a test-only reset or
  make snapshots derive deterministically from the storage/event source; clear
  storage and unmount every hook test.
- **Large text exposes overflow in pre/table content.** Keep overflow on the
  content element, preserve pane width, and cover both constructs in the mobile
  matrix.
- **Reader settings accidentally become theme authoring requirements.** Keep the
  schema and registry unchanged and prove theme switching does not change the
  reader envelope.

## Definition of done

The controls are complete when the three accessible Settings preferences are
versioned and resilient, affect only normalized reader content across the shared
detail pane, preserve current defaults and theme behavior, clamp safely at
narrow widths, and pass the validation matrix. After implementation and
verification, move this plan to `docs/history/` in the same change that marks
the roadmap item complete; neither documentation transition is part of this
planning-only task.

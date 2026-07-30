# Full Theme-ability Plan

## Status

Implemented. The current app has a typed theme contract, runtime theme
application, built-in theme registry, Settings theme picker, persistence tests,
contrast tests, and `docs/guides/theme-development.md`. Keep this plan as
context until it is moved to `docs/history/`.

## Goal

Make the web app support multiple named themes with a clear token contract, runtime switching, durable persistence, and accessibility checks, while keeping existing behavior stable during rollout.

## Current State

- Tokens are centralized in `web/src/index.css`, but only two theme modes are supported through `:root` and `.dark`.
- Theme state in `web/src/hooks/useTheme.ts` is limited to `"light" | "dark"`.
- Some components still branch behavior directly on dark mode (`LeftRail`, `TopBar`, `AppShell`, `MarkdownContent`).
- Fonts and decorative textures are partly hard-coded (`web/index.html`, `web/src/index.css`).

## Scope

### In Scope

- Named themes beyond light/dark.
- A versioned theme token schema and validation.
- Runtime theme switching and persistence.
- Removing UI behavior that depends on direct dark-mode checks.
- Theme picker in Settings.
- Automated checks for token completeness and baseline contrast.
- Contributor documentation for adding new themes.

### Out of Scope (Initial Delivery)

- User-authored theme editing UI.
- Remote theme marketplace or sync.
- Per-page/per-component theme overrides.
- Dynamic image generation for themed assets.

## Deliverables

1. Theme domain model and token contract (TypeScript + docs).
2. Runtime theme engine using named theme IDs on the root element.
3. Updated UI components that rely on semantic tokens instead of dark checks.
4. Settings page controls for selecting themes.
5. Test coverage for schema validation and rendering across themes.
6. "How to add a theme" guide.

## Implementation Plan

### Phase 1: Theme Contract and Runtime Foundation

#### Work

- Add a typed theme model, for example under `web/src/theme/`:
  - `theme.types.ts` with required token groups.
  - `theme.schema.ts` (zod or equivalent) for runtime validation.
  - `theme.registry.ts` with built-in themes.
- Define a canonical token set that maps to current CSS vars:
  - Surface/background/on-surface roles.
  - Primary/secondary/error roles.
  - Source/status/triage/link roles.
  - Typography stacks and size scale hooks.
  - Radius/shadow values.
- Add a root theme application utility that writes `data-theme="<id>"` to `document.documentElement`.
- Replace dark-only assumptions in `useTheme` with a `themeId` model and safe fallback.
- Migrate persistence key from `hermione-theme` to a new key (for example `hermione-theme-id`) with backward compatibility.

#### Acceptance Criteria

- App can apply at least three named themes (including the two current visual variants).
- Reload preserves selected theme.
- If stored theme is unknown, app falls back to default without crashing.

### Phase 2: CSS Token Refactor for Named Themes

#### Work

- Refactor `web/src/index.css` so tokens are grouped by `[data-theme="..."]` selectors.
- Keep semantic Tailwind mappings stable (`--color-*`, `--font-*`, `--radius-*`, `--shadow-*`).
- Move decorative concerns (paper texture, optional overlays) behind theme-controlled tokens/flags.
- Ensure markdown prose styles do not rely on fixed palette presets that bypass theme tokens.

#### Acceptance Criteria

- Switching themes changes all primary surfaces, text, borders, and accents without per-component overrides.
- No visual regression for current default theme relative to baseline.

### Phase 3: Component De-coupling from Dark Mode

#### Work

- Remove direct `theme === "dark"` UI branching where theme identity should not change content:
  - `web/src/components/shell/LeftRail.tsx`
  - `web/src/components/shell/TopBar.tsx`
  - `web/src/components/shell/AppShell.tsx`
- Keep only behavior that truly needs theme metadata (for example optional decorative layer), exposed through a typed theme config.
- Replace any direct `dark:` utility dependence where semantic tokens can express intent.

#### Acceptance Criteria

- Theme switching requires no hard-coded dark-mode branches for copy, key color decisions, or structural classes.
- Shell and shared components render correctly for each built-in theme.

### Phase 4: Settings Integration and UX

#### Work

- Add a Theme section to `web/src/pages/SettingsPage.tsx`:
  - Theme list/grid with label and short description.
  - Preview swatches.
  - Active selection indicator.
  - Reset to default action.
- Persist selection through the updated theme hook.
- Add keyboard and screen-reader friendly semantics.

#### Acceptance Criteria

- User can switch theme in Settings and see changes immediately.
- Selection persists across reload and navigation.
- Controls are accessible with keyboard and announced correctly.

### Phase 5: Testing, Validation, and Documentation

#### Work

- Add unit tests:
  - Theme schema rejects incomplete packs.
  - Theme registry guarantees required fields.
  - Persistence migration from legacy `hermione-theme` works.
- Add UI/render tests for at least one shell page under each built-in theme.
- Add baseline contrast checks for critical token pairs:
  - body text on background
  - muted text on surface
  - button text on button background
  - destructive text/background pairs
- Document:
  - token requirements
  - naming conventions
  - accessibility thresholds
  - steps to add a new theme

#### Acceptance Criteria

- CI fails on missing tokens or invalid theme definitions.
- CI includes checks that run through all built-in themes.
- New contributor can add a theme from docs without reading implementation internals.

## File-Level Change Map

- Update: `web/src/hooks/useTheme.ts`
- Update: `web/src/index.css`
- Update: `web/src/components/shell/LeftRail.tsx`
- Update: `web/src/components/shell/TopBar.tsx`
- Update: `web/src/components/shell/AppShell.tsx`
- Update: `web/src/components/shared/MarkdownContent.tsx`
- Update: `web/src/pages/SettingsPage.tsx`
- Add: `web/src/theme/theme.types.ts`
- Add: `web/src/theme/theme.schema.ts`
- Add: `web/src/theme/theme.registry.ts`
- Add: `web/src/theme/theme.runtime.ts`
- Add tests under `web/src/**/__tests__/` (or project test convention)
- Add doc: `docs/guides/theme-development.md`

## Rollout Strategy

1. Ship runtime and schema behind current default visuals first.
2. Migrate component branches and settings UI in small PRs.
3. Enable additional themes once checks are green.
4. Remove temporary compatibility paths after one stable cycle.

## Risks and Mitigations

- Incomplete token coverage causes inconsistent UI.
  - Mitigation: schema-enforced required tokens + snapshot checks.
- Third-party style presets bypass tokens (notably markdown prose).
  - Mitigation: wrap with tokenized classes and explicit prose theme mapping.
- Regressions in existing dark/light visuals.
  - Mitigation: baseline screenshot comparison and staged rollout.

## Effort Estimate

- MVP (named themes + runtime switch + settings + core tests): 4-6 dev days.
- Full platform pass (validation hardening + broader tests + docs polish): 1.5-2.5 weeks total.

## Definition of Done

- Multiple named themes supported and selectable in-app.
- Theme token schema is enforced in code and tests.
- Components no longer depend on direct dark-mode branching for visual logic.
- Accessibility checks pass for required token pairs.
- Theme authoring guide is published and accurate.

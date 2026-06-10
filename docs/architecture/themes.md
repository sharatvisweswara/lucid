# Theme Runtime

How Hermione's web theming works in the current implementation.

## Overview

The web app uses a typed theme registry in TypeScript as the source of truth.
At runtime, the selected theme is resolved from local storage (with legacy
migration), then applied by writing CSS custom properties to
`document.documentElement`.

The UI reads semantic Tailwind tokens (`bg-surface`, `text-on-surface`, etc.),
which map to those CSS variables in `web/src/index.css`.

## File map

- `web/src/theme/theme.types.ts`
  - Type contract for `ThemeDefinition`, `ThemeId`, token groups, and metadata.
- `web/src/theme/theme.schema.ts`
  - Runtime validation for required token paths and token formats.
- `web/src/theme/theme.registry.ts`
  - Built-in themes and registry invariants (duplicate id checks, required ids).
- `web/src/theme/theme.runtime.ts`
  - Theme resolution, persistence, root application, and toggle behavior.
- `web/src/hooks/useTheme.ts`
  - React hook used by components and Settings.
- `web/src/index.css`
  - Semantic token aliases and utilities; no built-in theme value blocks.

## Startup and persistence

1. `web/src/main.tsx` calls `applyStoredThemeOnLoad()` before React renders.
2. Runtime resolves the theme id from `hermione-theme-id`.
3. If missing, legacy key `hermione-theme` is migrated (`light`/`dark` -> theme id).
4. If neither exists, fallback uses `prefers-color-scheme` and default ids.
5. Runtime writes all theme variables to `document.documentElement.style`.

The selected theme id is persisted as `hermione-theme-id`.

## Application model

- Theme values are applied by `applyThemeIdToDocument(themeId)`.
- Runtime also sets `data-theme=<id>` on the root for inspection/debugging.
- Runtime toggles `.dark` class only to keep existing `dark:` utility behavior
  where still used.

The recommended component pattern is:

- Use semantic token classes (`bg-surface-container`, `text-outline`, etc.).
- Avoid direct dark checks in component code.
- Use theme metadata only for explicit theme-specific copy or labels.

## Validation and tests

Theme checks live in `web/src/theme/__tests__/`:

- schema rejects incomplete or invalid theme objects
- registry checks map/invariant correctness
- runtime validates legacy storage migration
- contrast checks enforce baseline token pair thresholds

Run with:

- `npm run test` (in `web/`)
- `npm run build` (in `web/`)

## Adding a theme

Add a new built-in theme by updating only the TypeScript theme system:

1. Extend `ThemeId` in `web/src/theme/theme.types.ts`.
2. Add a full `ThemeDefinition` in `web/src/theme/theme.registry.ts`.
3. Update defaults/system ids in `web/src/theme/theme.registry.ts` if needed.
4. Run `npm run test` and `npm run build` in `web/`.
5. Verify selection and persistence from Settings.

No per-theme CSS variable blocks are required in `web/src/index.css`.

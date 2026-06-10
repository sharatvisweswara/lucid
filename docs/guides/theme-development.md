# Theme Development Guide

This guide defines the required token contract for web themes, naming rules, accessibility targets, and the workflow to add a new built-in theme.

## Theme Contract

Theme definitions live under `web/src/theme/` and must satisfy `ThemeDefinition` from `web/src/theme/theme.types.ts` and runtime validation in `web/src/theme/theme.schema.ts`.

Every theme must include:

- `meta`
  - `id`: stable slug identifier used in persistence and `data-theme`.
  - `name`: user-facing name shown in Settings.
  - `description`: short user-facing description.
  - `appearance`: `light` or `dark`.
  - `shell` (optional): `railTitle` and `railSubtitle`.
- `tokens.colors`
  - `surface`: `background`, `surface`, `surfaceDim`, `surfaceContainerLowest`, `surfaceContainerLow`, `surfaceContainer`, `surfaceContainerHigh`, `surfaceContainerHighest`, `surfaceVariant`
  - `content`: `onBackground`, `onSurface`, `onSurfaceVariant`, `outline`, `outlineVariant`
  - `intent`: `primary`, `onPrimary`, `primaryContainer`, `onPrimaryContainer`, `secondary`, `onSecondary`, `secondaryContainer`, `onSecondaryContainer`, `error`, `onError`, `errorContainer`, `onErrorContainer`
  - `source`: `github`, `email`, `rss`
  - `status`: `processing`, `ready`, `failed`
  - `triage`: `urgent`, `needsReply`, `informational`, `promotional`
  - `link`: `supports`
  - `controls`: `scrollbarThumb`, `scrollbarThumbHover`
- `tokens.typography`
  - `displayStack`, `bodyStack`, `labelStack`, `monoStack`
- `tokens.radius`
  - `sm`, `md`, `lg`, `xl`
- `tokens.shadows`
  - `raised`

Validation requires all color tokens to be 6- or 8-digit hex values (`#RRGGBB` or `#RRGGBBAA`).

## Naming Conventions

- Theme IDs use lowercase kebab-case, for example `sage-ledger`.
- IDs should describe visual intent, not implementation details.
- Keep names short and readable in the Settings list.
- Descriptions should explain usage context in one sentence.
- Token names are semantic and must match the contract exactly.

## Accessibility Targets

The test suite enforces baseline contrast checks for each built-in theme.

- Body text on background: `onBackground` vs `background` >= 4.5:1
- Muted text on surface: `onSurfaceVariant` vs `surface` >= 3.0:1
- Button text on primary button: `onPrimary` vs `primary` >= 4.5:1
- Destructive text on destructive background: `onError` vs `error` >= 4.5:1
- Destructive text on destructive container: `onErrorContainer` vs `errorContainer` >= 4.5:1

These are baseline checks. Review larger UI states visually as part of PR review.

## Add a New Built-in Theme

1. Add the new theme id to `ThemeId` in `web/src/theme/theme.types.ts`.
2. Add a full theme object to `BUILTIN_THEMES` in `web/src/theme/theme.registry.ts`.
3. Choose whether it should be used by `DEFAULT_THEME_ID`, `SYSTEM_LIGHT_THEME_ID`, or `SYSTEM_DARK_THEME_ID`.
4. Add the CSS variable block in `web/src/index.css` under `:root[data-theme="<theme-id>"]`.
5. Run validation and contrast checks:
   - `npm run test`
   - `npm run build`
6. Open the app and verify Settings can select the theme and persistence works across reloads.

## Test Coverage Related to Themes

Theme tests are under `web/src/theme/__tests__/` and cover:

- schema rejection of incomplete or invalid token packs
- registry invariants for built-in themes
- legacy storage migration from `hermione-theme` to `hermione-theme-id`
- baseline contrast checks for required token pairs

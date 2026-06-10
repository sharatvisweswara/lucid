import {
  BUILTIN_THEME_BY_ID,
  DEFAULT_THEME_ID,
  SYSTEM_DARK_THEME_ID,
  SYSTEM_LIGHT_THEME_ID,
} from "./theme.registry";
import type { ThemeDefinition, ThemeId } from "./theme.types";

export const THEME_ID_STORAGE_KEY = "hermione-theme-id";
export const LEGACY_THEME_STORAGE_KEY = "hermione-theme";
export const LIGHT_THEME_STORAGE_KEY = "hermione-light-theme-id";
export const DARK_THEME_STORAGE_KEY = "hermione-dark-theme-id";

const LEGACY_THEME_MAP: Record<"light" | "dark", ThemeId> = {
  light: SYSTEM_LIGHT_THEME_ID,
  dark: SYSTEM_DARK_THEME_ID,
};

function parseThemeId(value: string | null): ThemeId | null {
  if (!value) {
    return null;
  }

  return value in BUILTIN_THEME_BY_ID ? (value as ThemeId) : null;
}

function readStoredThemeId(): ThemeId | null {
  if (typeof window === "undefined") {
    return null;
  }

  const storedId = parseThemeId(window.localStorage.getItem(THEME_ID_STORAGE_KEY));
  if (storedId) {
    return storedId;
  }

  const legacyValue = window.localStorage.getItem(LEGACY_THEME_STORAGE_KEY);
  if (legacyValue === "light" || legacyValue === "dark") {
    const migratedThemeId = LEGACY_THEME_MAP[legacyValue];
    window.localStorage.setItem(THEME_ID_STORAGE_KEY, migratedThemeId);
    window.localStorage.removeItem(LEGACY_THEME_STORAGE_KEY);
    return migratedThemeId;
  }

  return null;
}

function resolveSystemThemeId(): ThemeId {
  if (typeof window === "undefined") {
    return DEFAULT_THEME_ID;
  }

  return window.matchMedia("(prefers-color-scheme: dark)").matches
    ? SYSTEM_DARK_THEME_ID
    : SYSTEM_LIGHT_THEME_ID;
}

export function resolveThemeId(value: string | null | undefined): ThemeId {
  return parseThemeId(value ?? null) ?? DEFAULT_THEME_ID;
}

export function resolveStoredThemeIdWithFallback(): ThemeId {
  return readStoredThemeId() ?? resolveSystemThemeId();
}

export function getThemeDefinition(themeId: ThemeId): ThemeDefinition {
  return BUILTIN_THEME_BY_ID[themeId];
}

export function isDarkTheme(themeId: ThemeId): boolean {
  return getThemeDefinition(themeId).meta.appearance === "dark";
}

function themeCssVariables(theme: ThemeDefinition): Record<string, string> {
  const { colors, typography, shadows, styles } = theme.tokens;
  return {
    "--background": colors.surface.background,
    "--surface": colors.surface.surface,
    "--surface-dim": colors.surface.surfaceDim,
    "--surface-container-lowest": colors.surface.surfaceContainerLowest,
    "--surface-container-low": colors.surface.surfaceContainerLow,
    "--surface-container": colors.surface.surfaceContainer,
    "--surface-container-high": colors.surface.surfaceContainerHigh,
    "--surface-container-highest": colors.surface.surfaceContainerHighest,
    "--surface-variant": colors.surface.surfaceVariant,
    "--surface-tint": colors.surface.surfaceTint,
    "--inverse-surface": colors.surface.inverseSurface,
    "--inverse-on-surface": colors.surface.inverseOnSurface,
    "--inverse-primary": colors.surface.inversePrimary,
    "--on-background": colors.content.onBackground,
    "--on-surface": colors.content.onSurface,
    "--on-surface-variant": colors.content.onSurfaceVariant,
    "--outline": colors.content.outline,
    "--outline-variant": colors.content.outlineVariant,
    "--primary": colors.intent.primary,
    "--on-primary": colors.intent.onPrimary,
    "--primary-container": colors.intent.primaryContainer,
    "--on-primary-container": colors.intent.onPrimaryContainer,
    "--secondary": colors.intent.secondary,
    "--on-secondary": colors.intent.onSecondary,
    "--secondary-container": colors.intent.secondaryContainer,
    "--on-secondary-container": colors.intent.onSecondaryContainer,
    "--tertiary": colors.intent.tertiary,
    "--error": colors.intent.error,
    "--on-error": colors.intent.onError,
    "--error-container": colors.intent.errorContainer,
    "--on-error-container": colors.intent.onErrorContainer,
    "--source-github": colors.source.github,
    "--source-email": colors.source.email,
    "--source-rss": colors.source.rss,
    "--status-processing": colors.status.processing,
    "--status-ready": colors.status.ready,
    "--status-failed": colors.status.failed,
    "--triage-urgent": colors.triage.urgent,
    "--triage-needs-reply": colors.triage.needsReply,
    "--triage-informational": colors.triage.informational,
    "--triage-promotional": colors.triage.promotional,
    "--link-supports": colors.link.supports,
    "--scrollbar-thumb": colors.controls.scrollbarThumb,
    "--scrollbar-thumb-hover": colors.controls.scrollbarThumbHover,
    "--font-display-stack": typography.displayStack,
    "--font-body-stack": typography.bodyStack,
    "--font-label-stack": typography.labelStack,
    "--font-mono-stack": typography.monoStack,
    "--shadow-raised": shadows.raised,
    "--rail-nav-active-indicator": styles.shell.railNavActiveIndicator,
    "--rail-nav-active-bg": styles.shell.railNavActiveBg,
    "--rail-nav-active-fg": styles.shell.railNavActiveFg,
    "--rail-nav-active-border": styles.shell.railNavActiveBorder,
    "--shell-search-bg": styles.shell.searchBg,
    "--shell-search-border": styles.shell.searchBorder,
    "--shell-execute-bg": styles.shell.executeBg,
    "--shell-execute-fg": styles.shell.executeFg,
    "--paper-texture-image": styles.texture.image,
    "--paper-texture-shell-opacity": styles.texture.shellOpacity,
    "--paper-texture-shell-visibility": styles.texture.shellVisibility,
    "--paper-texture-panel-opacity": styles.texture.panelOpacity,
    "--paper-texture-panel-visibility": styles.texture.panelVisibility,
  };
}

export function applyThemeIdToDocument(themeId: ThemeId): void {
  if (typeof document === "undefined") {
    return;
  }

  const root = document.documentElement;
  const theme = getThemeDefinition(themeId);
  const cssVariables = themeCssVariables(theme);

  for (const [key, value] of Object.entries(cssVariables)) {
    root.style.setProperty(key, value);
  }

  root.dataset.theme = themeId;
  root.classList.toggle("dark", theme.meta.appearance === "dark");
}

export function persistThemeId(themeId: ThemeId): void {
  if (typeof window === "undefined") {
    return;
  }

  window.localStorage.setItem(THEME_ID_STORAGE_KEY, themeId);
  window.localStorage.removeItem(LEGACY_THEME_STORAGE_KEY);
}

export function applyStoredThemeOnLoad(): ThemeId {
  const resolved = resolveStoredThemeIdWithFallback();
  applyThemeIdToDocument(resolved);
  return resolved;
}

export function toggleThemeId(currentThemeId: ThemeId): ThemeId {
  return isDarkTheme(currentThemeId) ? SYSTEM_LIGHT_THEME_ID : SYSTEM_DARK_THEME_ID;
}

export function readStoredLightTheme(): ThemeId {
  if (typeof window === "undefined") {
    return SYSTEM_LIGHT_THEME_ID;
  }
  return parseThemeId(window.localStorage.getItem(LIGHT_THEME_STORAGE_KEY)) ?? SYSTEM_LIGHT_THEME_ID;
}

export function readStoredDarkTheme(): ThemeId {
  if (typeof window === "undefined") {
    return SYSTEM_DARK_THEME_ID;
  }
  return parseThemeId(window.localStorage.getItem(DARK_THEME_STORAGE_KEY)) ?? SYSTEM_DARK_THEME_ID;
}

export function persistLightTheme(id: ThemeId): void {
  if (typeof window === "undefined") {
    return;
  }
  window.localStorage.setItem(LIGHT_THEME_STORAGE_KEY, id);
}

export function persistDarkTheme(id: ThemeId): void {
  if (typeof window === "undefined") {
    return;
  }
  window.localStorage.setItem(DARK_THEME_STORAGE_KEY, id);
}

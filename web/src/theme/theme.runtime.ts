import {
  BUILTIN_THEME_BY_ID,
  DEFAULT_THEME_ID,
  SYSTEM_DARK_THEME_ID,
  SYSTEM_LIGHT_THEME_ID,
} from "./theme.registry";
import type { ThemeDefinition, ThemeId } from "./theme.types";

export const THEME_ID_STORAGE_KEY = "hermione-theme-id";
export const LEGACY_THEME_STORAGE_KEY = "hermione-theme";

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

export function applyThemeIdToDocument(themeId: ThemeId): void {
  if (typeof document === "undefined") {
    return;
  }

  const root = document.documentElement;
  root.dataset.theme = themeId;
  root.classList.toggle("dark", isDarkTheme(themeId));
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

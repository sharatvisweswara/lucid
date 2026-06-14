import { useSyncExternalStore } from "react";
import {
  DARK_THEME_STORAGE_KEY,
  LIGHT_THEME_STORAGE_KEY,
  applyThemeIdToDocument,
  isDarkTheme,
  persistDarkTheme,
  persistLightTheme,
  persistThemeId,
  readStoredDarkTheme,
  readStoredLightTheme,
  resolveStoredThemeIdWithFallback,
} from "@/theme/theme.runtime";
import type { ThemeId } from "@/theme/theme.types";

type ThemeState = {
  theme: ThemeId;
  lightTheme: ThemeId;
  darkTheme: ThemeId;
};

const listeners = new Set<() => void>();
let themeState: ThemeState | null = null;

function hasStoredThemePreference(storageKey: string): boolean {
  if (typeof window === "undefined") {
    return false;
  }

  return window.localStorage.getItem(storageKey) !== null;
}

function resolveInitialThemeState(): ThemeState {
  const theme = resolveStoredThemeIdWithFallback();
  const storedLightTheme = readStoredLightTheme();
  const storedDarkTheme = readStoredDarkTheme();

  return {
    theme,
    lightTheme: hasStoredThemePreference(LIGHT_THEME_STORAGE_KEY) || isDarkTheme(theme) ? storedLightTheme : theme,
    darkTheme: hasStoredThemePreference(DARK_THEME_STORAGE_KEY) || !isDarkTheme(theme) ? storedDarkTheme : theme,
  };
}

function getThemeState(): ThemeState {
  if (!themeState) {
    themeState = resolveInitialThemeState();
    persistThemeId(themeState.theme);
    persistLightTheme(themeState.lightTheme);
    persistDarkTheme(themeState.darkTheme);
  }

  return themeState;
}

function emitThemeState(nextState: ThemeState): void {
  themeState = nextState;
  applyThemeIdToDocument(nextState.theme);
  persistThemeId(nextState.theme);
  persistLightTheme(nextState.lightTheme);
  persistDarkTheme(nextState.darkTheme);
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function setLightTheme(id: ThemeId): void {
  const currentState = getThemeState();
  emitThemeState({
    ...currentState,
    lightTheme: id,
    theme: isDarkTheme(currentState.theme) ? currentState.theme : id,
  });
}

function setDarkTheme(id: ThemeId): void {
  const currentState = getThemeState();
  emitThemeState({
    ...currentState,
    darkTheme: id,
    theme: isDarkTheme(currentState.theme) ? id : currentState.theme,
  });
}

function toggle(): void {
  const currentState = getThemeState();
  emitThemeState({
    ...currentState,
    theme: isDarkTheme(currentState.theme) ? currentState.lightTheme : currentState.darkTheme,
  });
}

export function useTheme() {
  const { theme, lightTheme, darkTheme } = useSyncExternalStore(subscribe, getThemeState, getThemeState);
  return { theme, lightTheme, darkTheme, setLightTheme, setDarkTheme, toggle };
}

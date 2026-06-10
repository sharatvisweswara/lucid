import { useEffect, useState } from "react";
import {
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

export function useTheme() {
  const [lightTheme, setLightThemeState] = useState<ThemeId>(() => readStoredLightTheme());
  const [darkTheme, setDarkThemeState] = useState<ThemeId>(() => readStoredDarkTheme());
  const [theme, setThemeState] = useState<ThemeId>(() => resolveStoredThemeIdWithFallback());

  useEffect(() => {
    applyThemeIdToDocument(theme);
    persistThemeId(theme);
  }, [theme]);

  const setLightTheme = (id: ThemeId) => {
    setLightThemeState(id);
    persistLightTheme(id);
    if (!isDarkTheme(theme)) setThemeState(id);
  };

  const setDarkTheme = (id: ThemeId) => {
    setDarkThemeState(id);
    persistDarkTheme(id);
    if (isDarkTheme(theme)) setThemeState(id);
  };

  const toggle = () => {
    const light = readStoredLightTheme();
    const dark = readStoredDarkTheme();
    setThemeState(isDarkTheme(theme) ? light : dark);
  };

  return { theme, lightTheme, darkTheme, setLightTheme, setDarkTheme, toggle };
}

import { useEffect, useState } from "react";
import {
  applyThemeIdToDocument,
  persistThemeId,
  resolveStoredThemeIdWithFallback,
  toggleThemeId,
} from "@/theme/theme.runtime";
import type { ThemeId } from "@/theme/theme.types";

export function useTheme() {
  const [theme, setTheme] = useState<ThemeId>(() => resolveStoredThemeIdWithFallback());

  useEffect(() => {
    applyThemeIdToDocument(theme);
    persistThemeId(theme);
  }, [theme]);

  const toggle = () => setTheme((current) => toggleThemeId(current));

  return { theme, setTheme, toggle };
}

import { describe, expect, it } from "vitest";
import {
  BUILTIN_THEME_BY_ID,
  BUILTIN_THEMES,
  DEFAULT_THEME_ID,
  SYSTEM_DARK_THEME_ID,
  SYSTEM_LIGHT_THEME_ID,
} from "@/theme/theme.registry";
import { assertThemeDefinition } from "@/theme/theme.schema";

describe("theme registry", () => {
  it("contains only valid theme definitions", () => {
    for (const theme of BUILTIN_THEMES) {
      expect(() => assertThemeDefinition(theme)).not.toThrow();
    }
  });

  it("creates an id map with matching entries", () => {
    expect(Object.keys(BUILTIN_THEME_BY_ID)).toHaveLength(BUILTIN_THEMES.length);

    for (const theme of BUILTIN_THEMES) {
      expect(BUILTIN_THEME_BY_ID[theme.meta.id]).toBe(theme);
    }
  });

  it("exposes required system theme ids", () => {
    expect(BUILTIN_THEME_BY_ID[DEFAULT_THEME_ID]).toBeDefined();
    expect(BUILTIN_THEME_BY_ID[SYSTEM_DARK_THEME_ID]).toBeDefined();
    expect(BUILTIN_THEME_BY_ID[SYSTEM_LIGHT_THEME_ID]).toBeDefined();
  });
});

import { describe, expect, it } from "vitest";
import { BUILTIN_THEMES } from "@/theme/theme.registry";
import { assertThemeDefinition, isThemeDefinition } from "@/theme/theme.schema";

describe("theme schema", () => {
  it("rejects incomplete theme packs", () => {
    const incompleteTheme = structuredClone(BUILTIN_THEMES[0]) as unknown as Record<string, unknown>;
    delete (incompleteTheme.tokens as Record<string, unknown>).colors;

    expect(isThemeDefinition(incompleteTheme)).toBe(false);
    expect(() => assertThemeDefinition(incompleteTheme)).toThrow(/tokens\.colors\.surface\.background/);
  });

  it("rejects invalid color token values", () => {
    const invalidTheme = structuredClone(BUILTIN_THEMES[0]) as unknown as {
      tokens: { colors: { intent: { primary: string } } };
    };
    invalidTheme.tokens.colors.intent.primary = "rgb(0, 0, 0)";

    expect(isThemeDefinition(invalidTheme)).toBe(false);
    expect(() => assertThemeDefinition(invalidTheme)).toThrow(/tokens\.colors\.intent\.primary/);
  });
});

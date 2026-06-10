import type { ThemeDefinition } from "./theme.types";

function hasText(value: unknown): value is string {
  return typeof value === "string" && value.trim().length > 0;
}

export function isThemeDefinition(value: unknown): value is ThemeDefinition {
  if (!value || typeof value !== "object") {
    return false;
  }

  const theme = value as Partial<ThemeDefinition>;

  if (!theme.meta || !theme.tokens) {
    return false;
  }

  return hasText(theme.meta.id) && hasText(theme.meta.name) && hasText(theme.meta.description);
}

export function assertThemeDefinition(value: unknown): asserts value is ThemeDefinition {
  if (!isThemeDefinition(value)) {
    throw new Error("Invalid theme definition");
  }
}

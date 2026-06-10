import type { ThemeDefinition } from "./theme.types";

type ThemeValidationResult = {
  valid: boolean;
  errors: string[];
};

const REQUIRED_THEME_PATHS = [
  "meta.id",
  "meta.name",
  "meta.description",
  "meta.appearance",
  "tokens.colors.surface.background",
  "tokens.colors.surface.surface",
  "tokens.colors.surface.surfaceDim",
  "tokens.colors.surface.surfaceContainerLowest",
  "tokens.colors.surface.surfaceContainerLow",
  "tokens.colors.surface.surfaceContainer",
  "tokens.colors.surface.surfaceContainerHigh",
  "tokens.colors.surface.surfaceContainerHighest",
  "tokens.colors.surface.surfaceVariant",
  "tokens.colors.surface.surfaceTint",
  "tokens.colors.surface.inverseSurface",
  "tokens.colors.surface.inverseOnSurface",
  "tokens.colors.surface.inversePrimary",
  "tokens.colors.content.onBackground",
  "tokens.colors.content.onSurface",
  "tokens.colors.content.onSurfaceVariant",
  "tokens.colors.content.outline",
  "tokens.colors.content.outlineVariant",
  "tokens.colors.intent.primary",
  "tokens.colors.intent.onPrimary",
  "tokens.colors.intent.primaryContainer",
  "tokens.colors.intent.onPrimaryContainer",
  "tokens.colors.intent.secondary",
  "tokens.colors.intent.onSecondary",
  "tokens.colors.intent.secondaryContainer",
  "tokens.colors.intent.onSecondaryContainer",
  "tokens.colors.intent.error",
  "tokens.colors.intent.onError",
  "tokens.colors.intent.errorContainer",
  "tokens.colors.intent.onErrorContainer",
  "tokens.colors.intent.tertiary",
  "tokens.colors.source.github",
  "tokens.colors.source.email",
  "tokens.colors.source.rss",
  "tokens.colors.status.processing",
  "tokens.colors.status.ready",
  "tokens.colors.status.failed",
  "tokens.colors.triage.urgent",
  "tokens.colors.triage.needsReply",
  "tokens.colors.triage.informational",
  "tokens.colors.triage.promotional",
  "tokens.colors.link.supports",
  "tokens.colors.controls.scrollbarThumb",
  "tokens.colors.controls.scrollbarThumbHover",
  "tokens.typography.displayStack",
  "tokens.typography.bodyStack",
  "tokens.typography.labelStack",
  "tokens.typography.monoStack",
  "tokens.radius.sm",
  "tokens.radius.md",
  "tokens.radius.lg",
  "tokens.radius.xl",
  "tokens.shadows.raised",
  "tokens.styles.shell.railNavActiveIndicator",
  "tokens.styles.shell.railNavActiveBg",
  "tokens.styles.shell.railNavActiveFg",
  "tokens.styles.shell.railNavActiveBorder",
  "tokens.styles.shell.searchBg",
  "tokens.styles.shell.searchBorder",
  "tokens.styles.shell.executeBg",
  "tokens.styles.shell.executeFg",
  "tokens.styles.texture.image",
  "tokens.styles.texture.shellOpacity",
  "tokens.styles.texture.shellVisibility",
  "tokens.styles.texture.panelOpacity",
  "tokens.styles.texture.panelVisibility",
] as const;

const COLOR_TOKEN_PATHS = REQUIRED_THEME_PATHS.filter((path) => path.includes("tokens.colors."));
const APPEARANCES = new Set(["light", "dark"]);
const HEX_COLOR_TOKEN = /^#(?:[A-Fa-f0-9]{6}|[A-Fa-f0-9]{8})$/;

function hasText(value: unknown): value is string {
  return typeof value === "string" && value.trim().length > 0;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === "object";
}

function getPathValue(root: Record<string, unknown>, path: string): unknown {
  const segments = path.split(".");
  let current: unknown = root;

  for (const segment of segments) {
    if (!isRecord(current) || !(segment in current)) {
      return undefined;
    }

    current = current[segment];
  }

  return current;
}

export function validateThemeDefinition(value: unknown): ThemeValidationResult {
  if (!isRecord(value)) {
    return {
      valid: false,
      errors: ["theme definition must be an object"],
    };
  }

  const errors: string[] = [];

  for (const path of REQUIRED_THEME_PATHS) {
    const pathValue = getPathValue(value, path);
    if (!hasText(pathValue)) {
      errors.push(`${path} must be a non-empty string`);
    }
  }

  const appearance = getPathValue(value, "meta.appearance");
  if (hasText(appearance) && !APPEARANCES.has(appearance)) {
    errors.push("meta.appearance must be one of: light, dark");
  }

  for (const colorPath of COLOR_TOKEN_PATHS) {
    const colorValue = getPathValue(value, colorPath);
    if (hasText(colorValue) && !HEX_COLOR_TOKEN.test(colorValue)) {
      errors.push(`${colorPath} must be a 6- or 8-digit hex color`);
    }
  }

  const shell = getPathValue(value, "meta.shell");
  if (shell !== undefined) {
    if (!isRecord(shell)) {
      errors.push("meta.shell must be an object when provided");
    } else {
      const shellKeys = ["railTitle", "railSubtitle"] as const;
      for (const key of shellKeys) {
        const shellValue = shell[key];
        if (shellValue !== undefined && !hasText(shellValue)) {
          errors.push(`meta.shell.${key} must be a non-empty string when provided`);
        }
      }
    }
  }

  return {
    valid: errors.length === 0,
    errors,
  };
}

export function isThemeDefinition(value: unknown): value is ThemeDefinition {
  return validateThemeDefinition(value).valid;
}

export function assertThemeDefinition(value: unknown): asserts value is ThemeDefinition {
  const result = validateThemeDefinition(value);
  if (!result.valid) {
    throw new Error(`Invalid theme definition: ${result.errors.join("; ")}`);
  }
}

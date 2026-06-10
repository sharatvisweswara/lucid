import { describe, expect, it } from "vitest";
import { BUILTIN_THEMES } from "@/theme/theme.registry";
import type { ThemeDefinition } from "@/theme/theme.types";

type ContrastPair = {
  name: string;
  foreground: (theme: ThemeDefinition) => string;
  background: (theme: ThemeDefinition) => string;
  minRatio: number;
};

const REQUIRED_CONTRAST_PAIRS: ContrastPair[] = [
  {
    name: "body text on background",
    foreground: (theme) => theme.tokens.colors.content.onBackground,
    background: (theme) => theme.tokens.colors.surface.background,
    minRatio: 4.5,
  },
  {
    name: "muted text on surface",
    foreground: (theme) => theme.tokens.colors.content.onSurfaceVariant,
    background: (theme) => theme.tokens.colors.surface.surface,
    minRatio: 3,
  },
  {
    name: "button text on button background",
    foreground: (theme) => theme.tokens.colors.intent.onPrimary,
    background: (theme) => theme.tokens.colors.intent.primary,
    minRatio: 4.5,
  },
  {
    name: "destructive text on destructive background",
    foreground: (theme) => theme.tokens.colors.intent.onError,
    background: (theme) => theme.tokens.colors.intent.error,
    minRatio: 4.5,
  },
  {
    name: "destructive text on destructive container",
    foreground: (theme) => theme.tokens.colors.intent.onErrorContainer,
    background: (theme) => theme.tokens.colors.intent.errorContainer,
    minRatio: 4.5,
  },
];

function parseHexColor(color: string): [number, number, number] {
  const normalizedColor = color.replace("#", "");
  const hasAlpha = normalizedColor.length === 8;
  const rgbHex = hasAlpha ? normalizedColor.slice(0, 6) : normalizedColor;
  return [
    Number.parseInt(rgbHex.slice(0, 2), 16),
    Number.parseInt(rgbHex.slice(2, 4), 16),
    Number.parseInt(rgbHex.slice(4, 6), 16),
  ];
}

function toLinearChannel(channel: number): number {
  const normalized = channel / 255;
  return normalized <= 0.03928 ? normalized / 12.92 : ((normalized + 0.055) / 1.055) ** 2.4;
}

function relativeLuminance(color: string): number {
  const [red, green, blue] = parseHexColor(color);
  const linearRed = toLinearChannel(red);
  const linearGreen = toLinearChannel(green);
  const linearBlue = toLinearChannel(blue);
  return linearRed * 0.2126 + linearGreen * 0.7152 + linearBlue * 0.0722;
}

function contrastRatio(foreground: string, background: string): number {
  const foregroundLum = relativeLuminance(foreground);
  const backgroundLum = relativeLuminance(background);
  const lighter = Math.max(foregroundLum, backgroundLum);
  const darker = Math.min(foregroundLum, backgroundLum);
  return (lighter + 0.05) / (darker + 0.05);
}

describe("built-in theme contrast", () => {
  for (const theme of BUILTIN_THEMES) {
    it(`meets required contrast pairs for ${theme.meta.id}`, () => {
      for (const pair of REQUIRED_CONTRAST_PAIRS) {
        const foreground = pair.foreground(theme);
        const background = pair.background(theme);
        const ratio = contrastRatio(foreground, background);

        expect(
          ratio,
          `${theme.meta.id}: ${pair.name} (${foreground} on ${background}) has ratio ${ratio.toFixed(2)} and requires ${pair.minRatio}`,
        ).toBeGreaterThanOrEqual(pair.minRatio);
      }
    });
  }
});

import { assertThemeDefinition } from "./theme.schema";
import type { ThemeDefinition, ThemeId } from "./theme.types";

export const DEFAULT_THEME_ID: ThemeId = "paper-foundation";
export const SYSTEM_DARK_THEME_ID: ThemeId = "amber-midnight";
export const SYSTEM_LIGHT_THEME_ID: ThemeId = "paper-foundation";

export const BUILTIN_THEMES: readonly ThemeDefinition[] = [
  {
    meta: {
      id: "paper-foundation",
      name: "Paper Foundation",
      description: "Current light palette used by the app today.",
      appearance: "light",
      shell: {
        railTitle: "System",
        railSubtitle: "Paper Foundation",
      },
    },
    tokens: {
      colors: {
        surface: {
          background: "#fff8f3",
          surface: "#fff8f3",
          surfaceDim: "#e1d9cf",
          surfaceContainerLowest: "#ffffff",
          surfaceContainerLow: "#fbf2e8",
          surfaceContainer: "#f6ece3",
          surfaceContainerHigh: "#f0e7dd",
          surfaceContainerHighest: "#eae1d7",
          surfaceVariant: "#eae1d7",
          surfaceTint: "#595e71",
          inverseSurface: "#343029",
          inverseOnSurface: "#f8efe5",
          inversePrimary: "#c1c5dd",
        },
        content: {
          onBackground: "#1f1b15",
          onSurface: "#1f1b15",
          onSurfaceVariant: "#46464c",
          outline: "#76767d",
          outlineVariant: "#c7c6cd",
        },
        intent: {
          primary: "#181d2e",
          onPrimary: "#ffffff",
          primaryContainer: "#2d3244",
          onPrimaryContainer: "#959ab0",
          secondary: "#9b4241",
          onSecondary: "#ffffff",
          secondaryContainer: "#ff928e",
          onSecondaryContainer: "#782828",
          error: "#ba1a1a",
          onError: "#ffffff",
          errorContainer: "#ffdad6",
          onErrorContainer: "#93000a",
          tertiary: "#1e1e1a",
        },
        source: {
          github: "#181d2e",
          email: "#9b4241",
          rss: "#7c2c2b",
        },
        status: {
          processing: "#7c5743",
          ready: "#414659",
          failed: "#ba1a1a",
        },
        triage: {
          urgent: "#ba1a1a",
          needsReply: "#9b4241",
          informational: "#414659",
          promotional: "#76767d",
        },
        link: {
          supports: "#414659",
        },
        controls: {
          scrollbarThumb: "#eae1d7",
          scrollbarThumbHover: "#c7c6cd",
        },
      },
      typography: {
        displayStack: '"Ubuntu Sans", system-ui, sans-serif',
        bodyStack: '"Ubuntu Sans", system-ui, sans-serif',
        labelStack: '"Ubuntu Sans", system-ui, sans-serif',
        monoStack: '"Ubuntu Sans", system-ui, sans-serif',
      },
      radius: {
        sm: "4px",
        md: "4px",
        lg: "8px",
        xl: "12px",
      },
      shadows: {
        raised: "0 8px 32px rgba(31, 27, 21, 0.12)",
      },
      styles: {
        shell: {
          railNavActiveIndicator: "#9b4241",
          railNavActiveBg: "#f6ece3",
          railNavActiveFg: "#9b4241",
          railNavActiveBorder: "transparent",
          searchBg: "#f6ece3",
          searchBorder: "#c7c6cd",
          executeBg: "#9b4241",
          executeFg: "#ffffff",
        },
        texture: {
          image: 'url("https://www.transparenttextures.com/patterns/carbon-fibre.png")',
          shellOpacity: "0",
          shellVisibility: "hidden",
          panelOpacity: "0.03",
          panelVisibility: "visible",
        },
      },
    },
  },
  {
    meta: {
      id: "amber-midnight",
      name: "Amber Midnight",
      description: "Current dark palette used by the app today.",
      appearance: "dark",
      shell: {
        railTitle: "Workbench",
        railSubtitle: "Knowledge Management",
      },
    },
    tokens: {
      colors: {
        surface: {
          background: "#141312",
          surface: "#141312",
          surfaceDim: "#141312",
          surfaceContainerLowest: "#0f0e0d",
          surfaceContainerLow: "#1c1b1a",
          surfaceContainer: "#201f1e",
          surfaceContainerHigh: "#2b2a29",
          surfaceContainerHighest: "#363433",
          surfaceVariant: "#363433",
          surfaceTint: "#f2ca50",
          inverseSurface: "#e6e2df",
          inverseOnSurface: "#201f1e",
          inversePrimary: "#181d2e",
        },
        content: {
          onBackground: "#e6e2df",
          onSurface: "#e6e2df",
          onSurfaceVariant: "#d0c5af",
          outline: "#99907c",
          outlineVariant: "#4d4635",
        },
        intent: {
          primary: "#f2ca50",
          onPrimary: "#3c2f00",
          primaryContainer: "#d4af37",
          onPrimaryContainer: "#554300",
          secondary: "#dfc29f",
          onSecondary: "#3f2d15",
          secondaryContainer: "#5a452b",
          onSecondaryContainer: "#d0b492",
          error: "#ffb4ab",
          onError: "#690005",
          errorContainer: "#93000a",
          onErrorContainer: "#ffdad6",
          tertiary: "#d2cdca",
        },
        source: {
          github: "#f2ca50",
          email: "#dfc29f",
          rss: "#dfc29f",
        },
        status: {
          processing: "#e9c349",
          ready: "#d0c5af",
          failed: "#ffb4ab",
        },
        triage: {
          urgent: "#ffb4ab",
          needsReply: "#f2ca50",
          informational: "#d0c5af",
          promotional: "#99907c",
        },
        link: {
          supports: "#f2ca50",
        },
        controls: {
          scrollbarThumb: "#4d4635",
          scrollbarThumbHover: "#f2ca50",
        },
      },
      typography: {
        displayStack: '"Ubuntu Sans", system-ui, sans-serif',
        bodyStack: '"Ubuntu Sans", system-ui, sans-serif',
        labelStack: '"Ubuntu Sans", system-ui, sans-serif',
        monoStack: '"Ubuntu Sans", system-ui, sans-serif',
      },
      radius: {
        sm: "4px",
        md: "4px",
        lg: "8px",
        xl: "12px",
      },
      shadows: {
        raised: "0 8px 32px rgba(0, 0, 0, 0.45)",
      },
      styles: {
        shell: {
          railNavActiveIndicator: "#f2ca50",
          railNavActiveBg: "#241f1b",
          railNavActiveFg: "#f2ca50",
          railNavActiveBorder: "#f2ca50",
          searchBg: "#1c1b1a",
          searchBorder: "#353124",
          executeBg: "#f2ca50",
          executeFg: "#3c2f00",
        },
        texture: {
          image: 'url("https://www.transparenttextures.com/patterns/carbon-fibre.png")',
          shellOpacity: "0.03",
          shellVisibility: "visible",
          panelOpacity: "0.03",
          panelVisibility: "visible",
        },
      },
    },
  },
  {
    meta: {
      id: "sage-ledger",
      name: "Sage Ledger",
      description: "A cool light palette for long reading sessions.",
      appearance: "light",
      shell: {
        railTitle: "System",
        railSubtitle: "Paper Foundation",
      },
    },
    tokens: {
      colors: {
        surface: {
          background: "#f5f8f5",
          surface: "#f5f8f5",
          surfaceDim: "#d4ddd4",
          surfaceContainerLowest: "#ffffff",
          surfaceContainerLow: "#edf3ed",
          surfaceContainer: "#e5ece5",
          surfaceContainerHigh: "#dde5dd",
          surfaceContainerHighest: "#d5ddd5",
          surfaceVariant: "#d5ddd5",
          surfaceTint: "#26452c",
          inverseSurface: "#202620",
          inverseOnSurface: "#edf3ed",
          inversePrimary: "#9bc4d1",
        },
        content: {
          onBackground: "#1a211a",
          onSurface: "#1a211a",
          onSurfaceVariant: "#405040",
          outline: "#607060",
          outlineVariant: "#b9c5b9",
        },
        intent: {
          primary: "#26452c",
          onPrimary: "#ffffff",
          primaryContainer: "#3d6344",
          onPrimaryContainer: "#d2e7d4",
          secondary: "#365f6b",
          onSecondary: "#ffffff",
          secondaryContainer: "#9bc4d1",
          onSecondaryContainer: "#1b3f4a",
          error: "#b32c2c",
          onError: "#ffffff",
          errorContainer: "#ffd8d8",
          onErrorContainer: "#7f1212",
          tertiary: "#34443d",
        },
        source: {
          github: "#26452c",
          email: "#365f6b",
          rss: "#5d4d2d",
        },
        status: {
          processing: "#6c5e3d",
          ready: "#2f4f39",
          failed: "#b32c2c",
        },
        triage: {
          urgent: "#b32c2c",
          needsReply: "#365f6b",
          informational: "#2f4f39",
          promotional: "#607060",
        },
        link: {
          supports: "#365f6b",
        },
        controls: {
          scrollbarThumb: "#d5ddd5",
          scrollbarThumbHover: "#b9c5b9",
        },
      },
      typography: {
        displayStack: '"Ubuntu Sans", system-ui, sans-serif',
        bodyStack: '"Ubuntu Sans", system-ui, sans-serif',
        labelStack: '"Ubuntu Sans", system-ui, sans-serif',
        monoStack: '"Ubuntu Sans", system-ui, sans-serif',
      },
      radius: {
        sm: "4px",
        md: "4px",
        lg: "8px",
        xl: "12px",
      },
      shadows: {
        raised: "0 8px 32px rgba(26, 33, 26, 0.12)",
      },
      styles: {
        shell: {
          railNavActiveIndicator: "#365f6b",
          railNavActiveBg: "#e5ece5",
          railNavActiveFg: "#365f6b",
          railNavActiveBorder: "transparent",
          searchBg: "#e5ece5",
          searchBorder: "#b9c5b9",
          executeBg: "#365f6b",
          executeFg: "#ffffff",
        },
        texture: {
          image: 'url("https://www.transparenttextures.com/patterns/carbon-fibre.png")',
          shellOpacity: "0",
          shellVisibility: "hidden",
          panelOpacity: "0.03",
          panelVisibility: "visible",
        },
      },
    },
  },
] as const;

function buildThemeMap(themes: readonly ThemeDefinition[]): Readonly<Record<ThemeId, ThemeDefinition>> {
  const themeMap = {} as Record<ThemeId, ThemeDefinition>;

  for (const theme of themes) {
    assertThemeDefinition(theme);

    if (theme.meta.id in themeMap) {
      throw new Error(`Duplicate theme id in registry: ${theme.meta.id}`);
    }

    themeMap[theme.meta.id] = theme;
  }

  const requiredThemeIds: ThemeId[] = [DEFAULT_THEME_ID, SYSTEM_DARK_THEME_ID, SYSTEM_LIGHT_THEME_ID];
  for (const requiredThemeId of requiredThemeIds) {
    if (!(requiredThemeId in themeMap)) {
      throw new Error(`Missing required built-in theme: ${requiredThemeId}`);
    }
  }

  return themeMap;
}

export const BUILTIN_THEME_BY_ID = buildThemeMap(BUILTIN_THEMES);

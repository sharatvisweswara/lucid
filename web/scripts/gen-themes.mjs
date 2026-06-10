/**
 * One-off helper: generate M3 color tokens from seed hex colors using
 * @material/material-color-utilities. Outputs ThemeDefinition objects
 * for pasting into theme.registry.ts.
 *
 * Usage: node scripts/gen-themes.mjs
 */

import {
  SchemeTonalSpot,
  Hct,
  hexFromArgb,
  argbFromHex,
} from "@material/material-color-utilities";

const SEEDS = [
  { id: "ocean", hex: "#0077B6" },
  { id: "violet", hex: "#5C4AE4" },
  { id: "rose", hex: "#C1121F" },
];

const NAMES = {
  "ocean-light": ["ocean-reef", "Ocean Reef"],
  "ocean-dark": ["ocean-abyss", "Ocean Abyss"],
  "violet-light": ["violet-mist", "Violet Mist"],
  "violet-dark": ["violet-dusk", "Violet Dusk"],
  "rose-light": ["rose-dawn", "Rose Dawn"],
  "rose-dark": ["rose-noir", "Rose Noir"],
};

function hex(argb) {
  return hexFromArgb(argb);
}

function generateScheme(seedHex, isDark) {
  const argb = argbFromHex(seedHex);
  const hct = Hct.fromInt(argb);
  const scheme = new SchemeTonalSpot(hct, isDark, 0.0);
  return {
    surface: {
      background: hex(scheme.background),
      surface: hex(scheme.surface),
      surfaceDim: hex(scheme.surfaceDim),
      surfaceContainerLowest: hex(scheme.surfaceContainerLowest),
      surfaceContainerLow: hex(scheme.surfaceContainerLow),
      surfaceContainer: hex(scheme.surfaceContainer),
      surfaceContainerHigh: hex(scheme.surfaceContainerHigh),
      surfaceContainerHighest: hex(scheme.surfaceContainerHighest),
      surfaceVariant: hex(scheme.surfaceVariant),
      surfaceTint: hex(scheme.surfaceTint),
      inverseSurface: hex(scheme.inverseSurface),
      inverseOnSurface: hex(scheme.inverseOnSurface),
      inversePrimary: hex(scheme.inversePrimary),
    },
    content: {
      onBackground: hex(scheme.onBackground),
      onSurface: hex(scheme.onSurface),
      onSurfaceVariant: hex(scheme.onSurfaceVariant),
      outline: hex(scheme.outline),
      outlineVariant: hex(scheme.outlineVariant),
    },
    intent: {
      primary: hex(scheme.primary),
      onPrimary: hex(scheme.onPrimary),
      primaryContainer: hex(scheme.primaryContainer),
      onPrimaryContainer: hex(scheme.onPrimaryContainer),
      secondary: hex(scheme.secondary),
      onSecondary: hex(scheme.onSecondary),
      secondaryContainer: hex(scheme.secondaryContainer),
      onSecondaryContainer: hex(scheme.onSecondaryContainer),
      error: hex(scheme.error),
      onError: hex(scheme.onError),
      errorContainer: hex(scheme.errorContainer),
      onErrorContainer: hex(scheme.onErrorContainer),
      tertiary: hex(scheme.tertiary),
    },
  };
}

for (const { id, hex: seedHex } of SEEDS) {
  for (const isDark of [false, true]) {
    const appearance = isDark ? "dark" : "light";
    const key = `${id}-${appearance}`;
    const [themeId, themeName] = NAMES[key];
    const c = generateScheme(seedHex, isDark);

    const primary = c.intent.primary;
    const secondary = c.intent.secondary;
    const surfaceContainer = c.surface.surfaceContainer;
    const outlineVariant = c.content.outlineVariant;

    console.log(`\n// --- ${themeName} (seed: ${seedHex}) ---`);
    console.log(`{`);
    console.log(`  meta: {`);
    console.log(`    id: "${themeId}",`);
    console.log(`    name: "${themeName}",`);
    console.log(`    description: "M3 tonal spot scheme from seed ${seedHex}.",`);
    console.log(`    appearance: "${appearance}",`);
    console.log(`  },`);
    console.log(`  tokens: {`);
    console.log(`    colors: {`);
    console.log(`      surface: {`);
    for (const [k, v] of Object.entries(c.surface)) {
      console.log(`        ${k}: "${v}",`);
    }
    console.log(`      },`);
    console.log(`      content: {`);
    for (const [k, v] of Object.entries(c.content)) {
      console.log(`        ${k}: "${v}",`);
    }
    console.log(`      },`);
    console.log(`      intent: {`);
    for (const [k, v] of Object.entries(c.intent)) {
      console.log(`        ${k}: "${v}",`);
    }
    console.log(`      },`);
    console.log(`      source: {`);
    console.log(`        github: "${primary}",`);
    console.log(`        email: "${secondary}",`);
    console.log(`        rss: "${secondary}",`);
    console.log(`      },`);
    const processingColor = isDark ? c.intent.secondaryContainer : c.intent.secondary;
    const readyColor = isDark ? c.intent.primaryContainer : c.intent.primary;
    console.log(`      status: {`);
    console.log(`        processing: "${processingColor}",`);
    console.log(`        ready: "${readyColor}",`);
    console.log(`        failed: "${c.intent.error}",`);
    console.log(`      },`);
    console.log(`      triage: {`);
    console.log(`        urgent: "${c.intent.error}",`);
    console.log(`        needsReply: "${primary}",`);
    console.log(`        informational: "${c.content.onSurfaceVariant}",`);
    console.log(`        promotional: "${c.content.outline}",`);
    console.log(`      },`);
    console.log(`      link: {`);
    console.log(`        supports: "${primary}",`);
    console.log(`      },`);
    console.log(`      controls: {`);
    console.log(`        scrollbarThumb: "${outlineVariant}",`);
    console.log(`        scrollbarThumbHover: "${c.content.outline}",`);
    console.log(`      },`);
    console.log(`    },`);
    console.log(`    typography: {`);
    console.log(`      displayStack: '"Ubuntu Sans", system-ui, sans-serif',`);
    console.log(`      bodyStack: '"Ubuntu Sans", system-ui, sans-serif',`);
    console.log(`      labelStack: '"Ubuntu Sans", system-ui, sans-serif',`);
    console.log(`      monoStack: '"Ubuntu Sans", system-ui, sans-serif',`);
    console.log(`    },`);
    console.log(`    radius: { sm: "4px", md: "4px", lg: "8px", xl: "12px" },`);
    const shadowBase = isDark ? "0, 0, 0" : c.content.onBackground.replace("#", "").match(/../g).map(h => parseInt(h, 16)).join(", ");
    const shadowOpacity = isDark ? "0.45" : "0.12";
    console.log(`    shadows: {`);
    console.log(`      raised: "0 8px 32px rgba(${shadowBase}, ${shadowOpacity})",`);
    console.log(`    },`);
    const shellOpacity = isDark ? '"0.03"' : '"0"';
    const shellVisibility = isDark ? '"visible"' : '"hidden"';
    const activeBorder = isDark ? `"${primary}"` : '"transparent"';
    const activeBg = isDark ? `"${c.surface.surfaceContainerHigh}"` : `"${surfaceContainer}"`;
    console.log(`    styles: {`);
    console.log(`      shell: {`);
    console.log(`        railNavActiveIndicator: "${primary}",`);
    console.log(`        railNavActiveBg: ${activeBg},`);
    console.log(`        railNavActiveFg: "${primary}",`);
    console.log(`        railNavActiveBorder: ${activeBorder},`);
    console.log(`        searchBg: "${surfaceContainer}",`);
    console.log(`        searchBorder: "${outlineVariant}",`);
    console.log(`        executeBg: "${primary}",`);
    console.log(`        executeFg: "${c.intent.onPrimary}",`);
    console.log(`      },`);
    console.log(`      texture: {`);
    console.log(`        image: 'url("https://www.transparenttextures.com/patterns/carbon-fibre.png")',`);
    console.log(`        shellOpacity: ${shellOpacity},`);
    console.log(`        shellVisibility: ${shellVisibility},`);
    console.log(`        panelOpacity: "0.03",`);
    console.log(`        panelVisibility: "visible",`);
    console.log(`      },`);
    console.log(`    },`);
    console.log(`  },`);
    console.log(`},`);
  }
}

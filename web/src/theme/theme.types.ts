export type ThemeId =
  | "paper-foundation"
  | "amber-midnight"
  | "sage-ledger"
  | "ocean-reef"
  | "ocean-abyss"
  | "violet-mist"
  | "violet-dusk"
  | "rose-dawn"
  | "rose-noir";

export type ThemeAppearance = "light" | "dark";

export interface ThemeShellMetadata {
  railTitle?: string;
  railSubtitle?: string;
}

export interface ThemeMetadata {
  id: ThemeId;
  name: string;
  description: string;
  appearance: ThemeAppearance;
  shell?: ThemeShellMetadata;
}

export interface ThemeSurfaceTokens {
  background: string;
  surface: string;
  surfaceDim: string;
  surfaceContainerLowest: string;
  surfaceContainerLow: string;
  surfaceContainer: string;
  surfaceContainerHigh: string;
  surfaceContainerHighest: string;
  surfaceVariant: string;
  surfaceTint: string;
  inverseSurface: string;
  inverseOnSurface: string;
  inversePrimary: string;
}

export interface ThemeContentTokens {
  onBackground: string;
  onSurface: string;
  onSurfaceVariant: string;
  outline: string;
  outlineVariant: string;
}

export interface ThemeIntentTokens {
  primary: string;
  onPrimary: string;
  primaryContainer: string;
  onPrimaryContainer: string;
  secondary: string;
  onSecondary: string;
  secondaryContainer: string;
  onSecondaryContainer: string;
  error: string;
  onError: string;
  errorContainer: string;
  onErrorContainer: string;
  tertiary: string;
}

export interface ThemeSourceTokens {
  github: string;
  email: string;
  rss: string;
}

export interface ThemeStatusTokens {
  processing: string;
  ready: string;
  failed: string;
}

export interface ThemeTriageTokens {
  urgent: string;
  needsReply: string;
  informational: string;
  promotional: string;
}

export interface ThemeLinkTokens {
  supports: string;
}

export interface ThemeControlTokens {
  scrollbarThumb: string;
  scrollbarThumbHover: string;
}

export interface ThemeColorTokens {
  surface: ThemeSurfaceTokens;
  content: ThemeContentTokens;
  intent: ThemeIntentTokens;
  source: ThemeSourceTokens;
  status: ThemeStatusTokens;
  triage: ThemeTriageTokens;
  link: ThemeLinkTokens;
  controls: ThemeControlTokens;
}

export interface ThemeTypographyTokens {
  displayStack: string;
  bodyStack: string;
  labelStack: string;
  monoStack: string;
}

export interface ThemeRadiusTokens {
  sm: string;
  md: string;
  lg: string;
  xl: string;
}

export interface ThemeShadowTokens {
  raised: string;
}

export interface ThemeShellStyleTokens {
  railNavActiveIndicator: string;
  railNavActiveBg: string;
  railNavActiveFg: string;
  railNavActiveBorder: string;
  searchBg: string;
  searchBorder: string;
  executeBg: string;
  executeFg: string;
}

export interface ThemeTextureStyleTokens {
  image: string;
  shellOpacity: string;
  shellVisibility: string;
  panelOpacity: string;
  panelVisibility: string;
}

export interface ThemeStyleTokens {
  shell: ThemeShellStyleTokens;
  texture: ThemeTextureStyleTokens;
}

export interface ThemeTokens {
  colors: ThemeColorTokens;
  typography: ThemeTypographyTokens;
  radius: ThemeRadiusTokens;
  shadows: ThemeShadowTokens;
  styles: ThemeStyleTokens;
}

export interface ThemeDefinition {
  meta: ThemeMetadata;
  tokens: ThemeTokens;
}

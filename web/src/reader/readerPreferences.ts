export type ReaderFontSize = "small" | "standard" | "large";
export type ReaderTextWidth = "narrow" | "standard" | "wide";
export type ReaderSpacing = "compact" | "comfortable" | "relaxed";

export interface ReaderPreferences {
  fontSize: ReaderFontSize;
  textWidth: ReaderTextWidth;
  spacing: ReaderSpacing;
}

interface ReaderPreferencesEnvelope {
  version: typeof READER_PREFERENCES_STORAGE_VERSION;
  values: ReaderPreferences;
}

export const READER_PREFERENCES_STORAGE_KEY = "hermione-reader-preferences";
export const READER_PREFERENCES_STORAGE_VERSION = 1;
export const READER_PREFERENCES_CHANGE_EVENT = "hermione:reader-preferences-change";

export const DEFAULT_READER_PREFERENCES: Readonly<ReaderPreferences> = Object.freeze({
  fontSize: "standard",
  textWidth: "standard",
  spacing: "comfortable",
});

const FONT_SIZES = new Set<ReaderFontSize>(["small", "standard", "large"]);
const TEXT_WIDTHS = new Set<ReaderTextWidth>(["narrow", "standard", "wide"]);
const SPACINGS = new Set<ReaderSpacing>(["compact", "comfortable", "relaxed"]);

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function defaults(): ReaderPreferences {
  return { ...DEFAULT_READER_PREFERENCES };
}

export function sanitizeReaderPreferences(value: unknown): ReaderPreferences {
  if (!isRecord(value)) return defaults();
  return {
    fontSize: FONT_SIZES.has(value.fontSize as ReaderFontSize)
      ? (value.fontSize as ReaderFontSize)
      : DEFAULT_READER_PREFERENCES.fontSize,
    textWidth: TEXT_WIDTHS.has(value.textWidth as ReaderTextWidth)
      ? (value.textWidth as ReaderTextWidth)
      : DEFAULT_READER_PREFERENCES.textWidth,
    spacing: SPACINGS.has(value.spacing as ReaderSpacing)
      ? (value.spacing as ReaderSpacing)
      : DEFAULT_READER_PREFERENCES.spacing,
  };
}

export function parseReaderPreferences(raw: string | null): ReaderPreferences {
  if (!raw) return defaults();
  try {
    const parsed: unknown = JSON.parse(raw);
    if (
      !isRecord(parsed) ||
      parsed.version !== READER_PREFERENCES_STORAGE_VERSION ||
      !isRecord(parsed.values)
    ) {
      return defaults();
    }
    return sanitizeReaderPreferences(parsed.values);
  } catch {
    return defaults();
  }
}

function localStorageOrNull(): Storage | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

export function readReaderPreferences(): ReaderPreferences {
  const storage = localStorageOrNull();
  if (!storage) return defaults();
  try {
    return parseReaderPreferences(storage.getItem(READER_PREFERENCES_STORAGE_KEY));
  } catch {
    return defaults();
  }
}

export function persistReaderPreferences(value: ReaderPreferences): ReaderPreferences {
  const values = sanitizeReaderPreferences(value);
  const envelope: ReaderPreferencesEnvelope = {
    version: READER_PREFERENCES_STORAGE_VERSION,
    values,
  };
  const storage = localStorageOrNull();
  try {
    storage?.setItem(READER_PREFERENCES_STORAGE_KEY, JSON.stringify(envelope));
  } catch {
    // Browser storage is optional; the active session still receives the update below.
  }
  if (typeof window !== "undefined") {
    window.dispatchEvent(
      new CustomEvent<ReaderPreferences>(READER_PREFERENCES_CHANGE_EVENT, {
        detail: values,
      }),
    );
  }
  return values;
}

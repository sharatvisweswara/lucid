// @vitest-environment jsdom

import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  LEGACY_THEME_STORAGE_KEY,
  THEME_ID_STORAGE_KEY,
  resolveStoredThemeIdWithFallback,
} from "@/theme/theme.runtime";

function setMatchMedia(matches: boolean): void {
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    value: vi.fn().mockImplementation(() => ({
      matches,
      media: "(prefers-color-scheme: dark)",
      onchange: null,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  });
}

describe("theme persistence migration", () => {
  beforeEach(() => {
    window.localStorage.clear();
    setMatchMedia(false);
  });

  it("migrates legacy dark mode to the new theme id key", () => {
    window.localStorage.setItem(LEGACY_THEME_STORAGE_KEY, "dark");

    const resolved = resolveStoredThemeIdWithFallback();

    expect(resolved).toBe("amber-midnight");
    expect(window.localStorage.getItem(THEME_ID_STORAGE_KEY)).toBe("amber-midnight");
    expect(window.localStorage.getItem(LEGACY_THEME_STORAGE_KEY)).toBeNull();
  });

  it("uses the new key when both new and legacy values exist", () => {
    window.localStorage.setItem(THEME_ID_STORAGE_KEY, "sage-ledger");
    window.localStorage.setItem(LEGACY_THEME_STORAGE_KEY, "dark");

    const resolved = resolveStoredThemeIdWithFallback();

    expect(resolved).toBe("sage-ledger");
    expect(window.localStorage.getItem(THEME_ID_STORAGE_KEY)).toBe("sage-ledger");
    expect(window.localStorage.getItem(LEGACY_THEME_STORAGE_KEY)).toBe("dark");
  });
});

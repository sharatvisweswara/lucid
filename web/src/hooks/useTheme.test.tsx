// @vitest-environment jsdom

import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  DARK_THEME_STORAGE_KEY,
  LIGHT_THEME_STORAGE_KEY,
  THEME_ID_STORAGE_KEY,
} from "@/theme/theme.runtime";
import type { ThemeId } from "@/theme/theme.types";

type ThemeHookValue = {
  theme: ThemeId;
  lightTheme: ThemeId;
  darkTheme: ThemeId;
  setLightTheme: (id: ThemeId) => void;
  setDarkTheme: (id: ThemeId) => void;
  toggle: () => void;
};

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

async function renderThemeProbes(): Promise<{
  getSettingsTheme: () => ThemeHookValue;
  getTopBarTheme: () => ThemeHookValue;
  unmount: () => Promise<void>;
}> {
  vi.resetModules();
  const { useTheme } = await import("@/hooks/useTheme");

  let settingsTheme: ThemeHookValue | null = null;
  let topBarTheme: ThemeHookValue | null = null;
  const container = document.createElement("div");
  let root: Root | null = createRoot(container);
  document.body.appendChild(container);

  function SettingsProbe() {
    settingsTheme = useTheme();
    return null;
  }

  function TopBarProbe() {
    topBarTheme = useTheme();
    return null;
  }

  await act(async () => {
    root!.render(
      <>
        <SettingsProbe />
        <TopBarProbe />
      </>,
    );
  });

  return {
    getSettingsTheme: () => settingsTheme!,
    getTopBarTheme: () => topBarTheme!,
    unmount: async () => {
      await act(async () => {
        root?.unmount();
      });
      root = null;
      container.remove();
    },
  };
}

describe("useTheme", () => {
  beforeEach(() => {
    (globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
    window.localStorage.clear();
    document.documentElement.dataset.theme = "";
    document.documentElement.classList.remove("dark");
    setMatchMedia(false);
  });

  afterEach(() => {
    document.body.innerHTML = "";
  });

  it("shares theme state between settings selection and the top-bar toggle", async () => {
    window.localStorage.setItem(THEME_ID_STORAGE_KEY, "amber-midnight");

    const app = await renderThemeProbes();

    expect(app.getSettingsTheme().theme).toBe("amber-midnight");
    expect(app.getTopBarTheme().theme).toBe("amber-midnight");

    await act(async () => {
      app.getSettingsTheme().setLightTheme("sage-ledger");
    });

    expect(app.getSettingsTheme().lightTheme).toBe("sage-ledger");
    expect(app.getTopBarTheme().lightTheme).toBe("sage-ledger");
    expect(app.getTopBarTheme().theme).toBe("amber-midnight");

    await act(async () => {
      app.getTopBarTheme().toggle();
    });

    expect(app.getSettingsTheme().theme).toBe("sage-ledger");
    expect(app.getTopBarTheme().theme).toBe("sage-ledger");
    expect(window.localStorage.getItem(THEME_ID_STORAGE_KEY)).toBe("sage-ledger");
    expect(window.localStorage.getItem(LIGHT_THEME_STORAGE_KEY)).toBe("sage-ledger");
    expect(document.documentElement.dataset.theme).toBe("sage-ledger");
    expect(document.documentElement.classList.contains("dark")).toBe(false);

    await app.unmount();
  });

  it("restores the selected light theme and active theme after a fresh mount", async () => {
    window.localStorage.setItem(THEME_ID_STORAGE_KEY, "sage-ledger");

    let app = await renderThemeProbes();

    expect(app.getSettingsTheme().theme).toBe("sage-ledger");
    expect(app.getSettingsTheme().lightTheme).toBe("sage-ledger");
    expect(app.getSettingsTheme().darkTheme).toBe("amber-midnight");

    await act(async () => {
      app.getSettingsTheme().setDarkTheme("ocean-abyss");
    });

    await act(async () => {
      app.getSettingsTheme().toggle();
    });

    expect(window.localStorage.getItem(THEME_ID_STORAGE_KEY)).toBe("ocean-abyss");
    expect(window.localStorage.getItem(DARK_THEME_STORAGE_KEY)).toBe("ocean-abyss");

    await app.unmount();

    app = await renderThemeProbes();

    expect(app.getSettingsTheme().theme).toBe("ocean-abyss");
    expect(app.getSettingsTheme().lightTheme).toBe("sage-ledger");
    expect(app.getSettingsTheme().darkTheme).toBe("ocean-abyss");
    expect(app.getTopBarTheme().theme).toBe("ocean-abyss");

    await app.unmount();
  });
});

// @vitest-environment jsdom

import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ReaderPreferences } from "@/reader/readerPreferences";

type HookValue = {
  preferences: ReaderPreferences;
  setPreference: <Key extends keyof ReaderPreferences>(
    key: Key,
    value: ReaderPreferences[Key],
  ) => void;
  reset: () => void;
};

async function renderProbes() {
  vi.resetModules();
  const { READER_PREFERENCES_STORAGE_KEY } = await import("@/reader/readerPreferences");
  const { useReaderPreferences } = await import("./useReaderPreferences");
  const container = document.createElement("div");
  let root: Root | null = createRoot(container);
  let first: HookValue | null = null;
  let second: HookValue | null = null;

  function FirstProbe() {
    first = useReaderPreferences();
    return null;
  }

  function SecondProbe() {
    second = useReaderPreferences();
    return null;
  }

  await act(async () => {
    root!.render(
      <>
        <FirstProbe />
        <SecondProbe />
      </>,
    );
  });

  return {
    getFirst: () => first!,
    getSecond: () => second!,
    storageKey: READER_PREFERENCES_STORAGE_KEY,
    unmount: async () => {
      await act(async () => root?.unmount());
      root = null;
    },
  };
}

describe("useReaderPreferences", () => {
  beforeEach(() => {
    (globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT?: boolean })
      .IS_REACT_ACT_ENVIRONMENT = true;
    window.localStorage.clear();
  });

  afterEach(() => {
    document.body.innerHTML = "";
  });

  it("shares same-document updates and reset across consumers", async () => {
    const app = await renderProbes();

    await act(async () => app.getFirst().setPreference("fontSize", "large"));
    expect(app.getFirst().preferences.fontSize).toBe("large");
    expect(app.getSecond().preferences.fontSize).toBe("large");

    await act(async () => app.getSecond().reset());
    expect(app.getFirst().preferences).toEqual({
      fontSize: "standard",
      textWidth: "standard",
      spacing: "comfortable",
    });

    await app.unmount();
  });

  it("refreshes from a matching cross-tab storage event", async () => {
    const app = await renderProbes();
    const envelope = JSON.stringify({
      version: 1,
      values: { fontSize: "small", textWidth: "narrow", spacing: "compact" },
    });
    window.localStorage.setItem(app.storageKey, envelope);

    await act(async () => {
      window.dispatchEvent(
        new StorageEvent("storage", { key: app.storageKey, newValue: envelope }),
      );
    });

    expect(app.getFirst().preferences).toEqual({
      fontSize: "small",
      textWidth: "narrow",
      spacing: "compact",
    });
    await app.unmount();
  });
});

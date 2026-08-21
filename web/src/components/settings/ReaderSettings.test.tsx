// @vitest-environment jsdom

import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

async function renderSettings() {
  vi.resetModules();
  const { READER_PREFERENCES_STORAGE_KEY } = await import("@/reader/readerPreferences");
  const { ReaderSettings } = await import("./ReaderSettings");
  const container = document.createElement("div");
  document.body.appendChild(container);
  let root: Root | null = createRoot(container);

  await act(async () => root!.render(<ReaderSettings />));

  return {
    container,
    storageKey: READER_PREFERENCES_STORAGE_KEY,
    unmount: async () => {
      await act(async () => root?.unmount());
      root = null;
      container.remove();
    },
  };
}

describe("ReaderSettings", () => {
  beforeEach(() => {
    (globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT?: boolean })
      .IS_REACT_ACT_ENVIRONMENT = true;
    window.localStorage.clear();
  });

  afterEach(() => {
    document.body.innerHTML = "";
  });

  it("renders three native radio groups with the documented defaults", async () => {
    const view = await renderSettings();
    const fieldsets = view.container.querySelectorAll("fieldset");
    expect(fieldsets).toHaveLength(3);
    expect(Array.from(fieldsets, (field) => field.querySelector("legend")?.textContent)).toEqual([
      "Font size",
      "Text width",
      "Spacing",
    ]);
    expect(view.container.querySelectorAll('input[type="radio"]')).toHaveLength(9);
    expect(view.container.querySelector<HTMLInputElement>('#reader-font-size-standard')?.checked).toBe(true);
    expect(view.container.querySelector<HTMLInputElement>('#reader-text-width-standard')?.checked).toBe(true);
    expect(view.container.querySelector<HTMLInputElement>('#reader-spacing-comfortable')?.checked).toBe(true);
    expect(
      view.container.querySelector<HTMLButtonElement>('button[aria-label="Reset reader settings"]')?.disabled,
    ).toBe(true);
    await view.unmount();
  });

  it("persists a choice immediately and resets the complete preference", async () => {
    const view = await renderSettings();
    const large = view.container.querySelector<HTMLInputElement>("#reader-font-size-large")!;

    await act(async () => large.click());
    expect(large.checked).toBe(true);
    expect(JSON.parse(window.localStorage.getItem(view.storageKey)!)).toMatchObject({
      version: 1,
      values: { fontSize: "large", textWidth: "standard", spacing: "comfortable" },
    });

    const reset = view.container.querySelector<HTMLButtonElement>(
      'button[aria-label="Reset reader settings"]',
    )!;
    expect(reset.disabled).toBe(false);
    await act(async () => reset.click());
    expect(view.container.querySelector<HTMLInputElement>("#reader-font-size-standard")?.checked).toBe(true);
    expect(reset.disabled).toBe(true);
    await view.unmount();
  });
});

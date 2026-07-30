import { afterEach, describe, expect, it, vi } from "vitest";
import { isTauriRuntime, openExternalUrl } from "./external-navigation";

const opener = vi.hoisted(() => ({ openUrl: vi.fn() }));

vi.mock("@tauri-apps/plugin-opener", () => opener);

afterEach(() => {
  delete (globalThis as typeof globalThis & { __TAURI_INTERNALS__?: unknown }).__TAURI_INTERNALS__;
  vi.clearAllMocks();
});

describe("external navigation", () => {
  it("leaves normal web navigation to the browser", async () => {
    expect(isTauriRuntime()).toBe(false);
    await expect(openExternalUrl("https://example.com/source")).resolves.toBe(false);
    expect(opener.openUrl).not.toHaveBeenCalled();
  });

  it("opens desktop URLs through Tauri's opener plugin", async () => {
    (globalThis as typeof globalThis & { __TAURI_INTERNALS__?: unknown }).__TAURI_INTERNALS__ = {};

    await expect(openExternalUrl("https://example.com/source")).resolves.toBe(true);
    expect(opener.openUrl).toHaveBeenCalledWith("https://example.com/source");
  });
});

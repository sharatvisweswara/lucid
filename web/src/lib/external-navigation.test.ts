import { afterEach, describe, expect, it, vi } from "vitest";
import { isExternalUrl, isTauriRuntime, openExternalUrl } from "./external-navigation";

const opener = vi.hoisted(() => ({ openUrl: vi.fn() }));

vi.mock("@tauri-apps/plugin-opener", () => opener);

afterEach(() => {
  delete (globalThis as typeof globalThis & { __TAURI_INTERNALS__?: unknown }).__TAURI_INTERNALS__;
  vi.clearAllMocks();
});

describe("external navigation", () => {
  it.each(["https://example.test/report", "http://example.test/report", "mailto:help@example.test"])("allows supported external URLs: %s", (url) => {
    expect(isExternalUrl(url)).toBe(true);
  });

  it.each(["javascript:alert(1)", "data:text/html,unsafe", "file:///tmp/private", "ftp://example.test", "#section", "/documents/abc", "not a URL"])("never passes an unsupported URL to the desktop opener: %s", async (url) => {
    (globalThis as typeof globalThis & { __TAURI_INTERNALS__?: unknown }).__TAURI_INTERNALS__ = {};
    expect(isExternalUrl(url)).toBe(false);
    await expect(openExternalUrl(url)).resolves.toBe(false);
    expect(opener.openUrl).not.toHaveBeenCalled();
  });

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

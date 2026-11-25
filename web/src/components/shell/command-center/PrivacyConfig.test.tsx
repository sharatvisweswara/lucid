// @vitest-environment jsdom

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { mockDataClient, setActiveDataClient } from "@/data";
import { ConnectorConfigView } from "./ConnectorConfigView";
import { DataStreamsSection } from "./DataStreamsSection";

const roots: Root[] = [];
function render(node: React.ReactNode) {
  const container = document.createElement("div");
  const root = createRoot(container);
  roots.push(root);
  document.body.append(container);
  act(() => root.render(<QueryClientProvider client={new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })}>{node}</QueryClientProvider>));
  return container;
}
function setValue(input: HTMLInputElement, value: string) {
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set?.call(input, value);
  input.dispatchEvent(new Event("input", { bubbles: true }));
}
async function settle() { await act(async () => { await new Promise((r) => setTimeout(r, 15)); }); }

describe("Privacy read-only setup", () => {
  beforeEach(() => {
    (globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
    setActiveDataClient(mockDataClient);
  });
  afterEach(() => {
    act(() => roots.splice(0).forEach((root) => root.unmount()));
    vi.restoreAllMocks();
    setActiveDataClient(mockDataClient);
    document.body.innerHTML = "";
  });

  it("masks the key, sends the selected scope once, then clears it after success", async () => {
    let finish!: (value: unknown) => void;
    const addPrivacyStream = vi.fn().mockReturnValue(new Promise((resolve) => { finish = resolve; }));
    setActiveDataClient({ ...mockDataClient, addPrivacyStream });
    const onIngested = vi.fn();
    const container = render(<ConnectorConfigView kind="privacy" onBack={vi.fn()} onIngested={onIngested} />);
    const key = container.querySelector<HTMLInputElement>('input[type="password"]')!;
    const since = container.querySelector<HTMLInputElement>('input[type="date"]')!;
    expect(key.required).toBe(true);
    expect(container.textContent).toContain("cannot create or change cards");
    act(() => { setValue(key, "private-fixture-key"); setValue(since, "2026-11-01"); });
    act(() => {
      container.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
      container.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    });
    await settle();
    expect(addPrivacyStream).toHaveBeenCalledExactlyOnceWith({ token: "private-fixture-key", environment: "live", history_start: "2026-11-01" });
    expect(container.querySelector('button[type="submit"]')?.hasAttribute("disabled")).toBe(true);
    expect(container.textContent).toContain("Checking access");
    expect(container.textContent).not.toContain("private-fixture-key");
    await act(async () => { finish({ id: "privacy" }); });
    await settle();
    expect(onIngested).toHaveBeenCalledOnce();
    expect(key.value).toBe("");
  });

  it("preserves correction fields on failure and allows a successful retry", async () => {
    const addPrivacyStream = vi.fn().mockRejectedValueOnce({ message: "Access denied: private-fixture-key" }).mockResolvedValueOnce({ id: "privacy" });
    setActiveDataClient({ ...mockDataClient, addPrivacyStream });
    const onIngested = vi.fn();
    const container = render(<ConnectorConfigView kind="privacy" onBack={vi.fn()} onIngested={onIngested} />);
    const key = container.querySelector<HTMLInputElement>('input[type="password"]')!;
    act(() => setValue(key, "private-fixture-key"));
    act(() => { container.querySelector<HTMLButtonElement>('button[type="submit"]')!.click(); });
    await settle();
    expect(key.value).toBe("private-fixture-key");
    expect(container.textContent).toContain("Access denied: [redacted]");
    expect(onIngested).not.toHaveBeenCalled();
    act(() => { container.querySelector<HTMLButtonElement>('button[type="submit"]')!.click(); });
    await settle();
    expect(onIngested).toHaveBeenCalledOnce();
  });

  it("shows partial history separately from a successful poll", async () => {
    const stream = await mockDataClient.addPrivacyStream({ token: "fixture", environment: "live", history_start: "2026-11-01" });
    setActiveDataClient({ ...mockDataClient, getStreams: vi.fn().mockResolvedValue([
      { ...stream, sync_status: "completed", sync_coverage: {
        history_start: "2026-11-01", checked_before: null, scan_in_progress: true, next_page: 2,
      } },
    ]) });
    const container = render(<DataStreamsSection onSelectConnector={vi.fn()} />);
    await settle();
    expect(container.textContent).toContain("Sync completed");
    expect(container.textContent).toContain("Import continuing (page 2)");
    expect(container.textContent).toContain("Transactions since 2026-11-01");
  });
});

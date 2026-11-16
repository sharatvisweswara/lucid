// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ActivityPage } from "./ActivityPage";
import { ActivityIndicator } from "@/components/activity/ActivityIndicator";
import { mockDataClient, setActiveDataClient } from "@/data";
import type { ActivityEvent, ActivityResponse } from "@/data/types";

(globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
vi.mock("@/components/shell/AppShell", () => ({
  AppShell: ({ children }: { children: ReactNode }) => <main>{children}</main>,
}));
vi.mock("@tanstack/react-router", () => ({
  Link: ({ children, to, search, ...props }: { children: ReactNode; to: string; search?: Record<string, string> }) => <a href={to + (search ? `?${new URLSearchParams(search)}` : "")} {...props}>{children}</a>,
}));

const event: ActivityEvent = {
  id: "9223372036854775001", run_id: "sync-run", category: "sync", status: "succeeded",
  stage: "poll", title: "Email checked", message: "No new matching messages.", occurred_at: "2026-11-15T18:00:00Z",
  duration_ms: 2500, stream_id: "source-1", document_id: null, source_name: "Personal email", document_title: null, counts: { checked: 12, captured: 0 },
};
const result = (patch: Partial<ActivityResponse> = {}): ActivityResponse => ({
  items: [event], next_cursor: null, active: [], observed_at: "2026-11-15T18:00:01Z", history_started_at: event.occurred_at, worker_status: "online", ...patch,
});
let root: Root;
let container: HTMLDivElement;
let client: QueryClient;
async function flush() { await act(async () => { await new Promise((resolve) => setTimeout(resolve, 10)); }); }
async function render(indicator = false) {
  root = createRoot(container);
  await act(async () => { root.render(<QueryClientProvider client={client}>{indicator ? <ActivityIndicator /> : <ActivityPage />}</QueryClientProvider>); });
  await flush();
}
function button(text: string) { return Array.from(container.querySelectorAll("button")).find((node) => node.textContent?.includes(text))!; }
async function click(text: string) { await act(async () => button(text).click()); await flush(); }
async function filter(label: string, value: string) {
  const select = container.querySelector<HTMLSelectElement>(`select[aria-label="${label}"]`)!;
  await act(async () => { select.value = value; select.dispatchEvent(new Event("change", { bubbles: true })); });
  await flush();
}

beforeEach(() => {
  setActiveDataClient(mockDataClient);
  container = document.createElement("div"); document.body.append(container);
  client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
});
afterEach(async () => {
  if (root) await act(async () => root.unmount());
  client.clear(); container.remove(); vi.restoreAllMocks();
});

describe("Activity transparency", () => {
  it("shows no-result polls, real zero counts, timing, run details and source settings", async () => {
    vi.spyOn(mockDataClient, "getActivity").mockResolvedValue(result());
    await render();
    expect(container.textContent).toContain("No new matching messages.");
    expect(container.textContent).toContain("0captured");
    expect(container.textContent).toContain("3s");
    expect(container.textContent).toContain(event.id);
    expect(container.querySelector('a[href="/settings?tab=sources"]')).not.toBeNull();
    expect(button("Older").disabled).toBe(true);
  });

  it("separates current processing from historical started events and links documents", async () => {
    const running = { ...event, id: "2", category: "processing" as const, status: "running" as const, stage: "embed", title: "Embedding document", document_id: "doc-1", document_title: "Meeting notes" };
    vi.spyOn(mockDataClient, "getActivity").mockResolvedValue(result({ items: [running], active: [running] }));
    await render();
    expect(container.textContent).toContain("Worker online");
    expect(container.textContent).toContain("Running");
    expect(container.textContent).toContain("Started");
    expect(container.querySelector('a[href="/library?selected=doc-1"]')).not.toBeNull();
    expect(container.textContent).not.toContain("No syncs or imports in progress");
  });

  it("keeps older history stable and resets pagination when filters change", async () => {
    const get = vi.spyOn(mockDataClient, "getActivity").mockImplementation(async (filters = {}) => {
      if (filters.category) return result({ items: [{ ...event, id: "processing", title: "Document finished" }] });
      if (filters.before) return result({ items: [{ ...event, id: "older", title: "Earlier source check" }] });
      return result({ next_cursor: "opaque-before" });
    });
    await render(); await click("Older");
    expect(container.textContent).toContain("Earlier source check");
    expect(container.textContent).toContain("current work still refreshes above");
    expect(get.mock.calls.some(([f]) => f?.before === "opaque-before")).toBe(true);
    await filter("Activity type", "processing");
    expect(container.textContent).toContain("Document finished");
    expect(container.textContent).not.toContain("Earlier source check");
    expect(get.mock.calls.at(-1)?.[0]).toEqual({ category: "processing" });
    expect(button("Latest")).toBeUndefined();
  });

  it("follows one run and clears conflicting filters so its entire lifecycle is visible", async () => {
    const get = vi.spyOn(mockDataClient, "getActivity").mockImplementation(async (filters = {}) => result({
      items: [{ ...event, title: filters.run_id ? "Selected run lifecycle" : "Email checked" }],
    }));
    await render(); await filter("Activity outcome", "failed");
    await click("Follow this run");
    expect(get.mock.calls.at(-1)?.[0]).toEqual({ run_id: "sync-run" });
    expect(container.textContent).toContain("Selected run lifecycle");
    expect(container.querySelector<HTMLSelectElement>('select[aria-label="Activity outcome"]')?.value).toBe("");
    await click("Clear run filter");
    expect(container.textContent).not.toContain("Following run");
  });

  it("shows filtered emptiness without clearing current work", async () => {
    vi.spyOn(mockDataClient, "getActivity").mockImplementation(async (filters = {}) => result({
      items: filters.status ? [] : [event],
      active: [{ ...event, id: "running", status: "running", title: "Checking email" }],
    }));
    await render(); await filter("Activity outcome", "failed");
    expect(container.textContent).toContain("No matching activity");
    expect(container.textContent).toContain("Checking email");
  });

  it("retains last known state and explicitly marks it stale when refresh fails, then recovers", async () => {
    const get = vi.spyOn(mockDataClient, "getActivity").mockResolvedValue(result());
    await render();
    get.mockRejectedValue(new Error("offline"));
    await act(async () => { await client.refetchQueries({ queryKey: ["activity"] }); });
    // The hook permits one retry, which also remains bounded here.
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 1100)); });
    expect(container.textContent).toContain("Showing the last known state");
    expect(container.textContent).toContain("No new matching messages.");
    expect(container.textContent).not.toContain("Worker online");
    get.mockResolvedValue(result());
    await click("Refresh");
    expect(container.textContent).toContain("Worker online");
    expect(container.textContent).not.toContain("Showing the last known state");
  });

  it("warns about an offline worker without implying queued work is running", async () => {
    vi.spyOn(mockDataClient, "getActivity").mockResolvedValue(result({ worker_status: "offline", active: [{ ...event, id: "queued", status: "queued", title: "Email sync queued" }] }));
    await render();
    expect(container.textContent).toContain("Worker offline");
    expect(container.textContent).toContain("Queued");
    expect(container.textContent).not.toContain("Running");
  });

  it("never presents unknown worker state as confirmed idle", async () => {
    vi.spyOn(mockDataClient, "getActivity").mockResolvedValue(result({ worker_status: "unknown" }));
    await render();
    expect(container.textContent).toContain("Current work cannot be confirmed");
    expect(container.textContent).toContain("Worker status is unavailable");
    expect(container.textContent).not.toContain("No syncs or imports in progress");
  });

  it("has a truthful empty first-run history", async () => {
    vi.spyOn(mockDataClient, "getActivity").mockResolvedValue(result({ items: [], history_started_at: null }));
    await render();
    expect(container.textContent).toContain("Activity will appear here");
    expect(container.textContent).toContain("earlier logs are not included");
  });

  it("flags an interrupted job even when another worker is online", async () => {
    vi.spyOn(mockDataClient, "getActivity").mockResolvedValue(result({ active: [{ ...event, status: "interrupted" }] }));
    await render(true);
    expect(container.querySelector('a[href="/activity"]')?.getAttribute("aria-label")).toBe("1 interrupted. Open activity stream");
  });

  it("makes current work discoverable in the global indicator", async () => {
    vi.spyOn(mockDataClient, "getActivity").mockResolvedValue(result({ active: [{ ...event, status: "running" }] }));
    await render(true);
    expect(container.querySelector('a[href="/activity"]')?.getAttribute("aria-label")).toBe("1 active. Open activity stream");
  });
});

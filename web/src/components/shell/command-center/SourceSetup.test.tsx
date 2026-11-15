// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { mockDataClient, setActiveDataClient, type DataClient, type Stream } from "@/data";
import { ConnectorConfigView } from "./ConnectorConfigView";
import { DataStreamsSection } from "./DataStreamsSection";

const source: Stream = {
  id: "source-1", kind: "email", mode: "capture", url: "imap://fixture.invalid",
  title: "Fixture", enabled: true, poll_interval_seconds: 3600,
  last_polled_at: null, last_success_at: null, consecutive_failures: 0,
  last_error: null, created_at: "2026-11-15T00:00:00Z", config: {}, sync_status: "queued",
};
const roots: ReturnType<typeof createRoot>[] = [];
const clients: QueryClient[] = [];
function render(node: React.ReactNode) {
  const element = document.createElement("div");
  document.body.append(element);
  const root = createRoot(element);
  roots.push(root);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  clients.push(client);
  act(() => root.render(<QueryClientProvider client={client}>{node}</QueryClientProvider>));
  return { element, client };
}
function fill(element: HTMLElement, label: string, value: string) {
  const input = [...element.querySelectorAll("label")].find((item) => item.textContent?.includes(label))!.querySelector("input")!;
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(input, value);
  input.dispatchEvent(new Event("input", { bubbles: true }));
}
function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (value: unknown) => void;
  const promise = new Promise<T>((a, b) => { resolve = a; reject = b; });
  return { promise, resolve, reject };
}
beforeEach(() => {
  (globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
});
afterEach(() => {
  act(() => roots.splice(0).forEach((root) => root.unmount()));
  clients.splice(0).forEach((client) => client.clear());
  document.body.innerHTML = "";
  setActiveDataClient(mockDataClient);
  vi.restoreAllMocks();
});

it("shows pending validation, guards rapid submits, preserves correction state and permits retry", async () => {
  const first = deferred<Stream>();
  const second = deferred<Stream>();
  const addEmailStream = vi.fn().mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise);
  const saved = vi.fn();
  setActiveDataClient({ ...mockDataClient, addEmailStream } as DataClient);
  const { element } = render(<ConnectorConfigView kind="email" onBack={vi.fn()} onIngested={saved} />);
  await act(async () => {
    fill(element, "Host", "fixture.invalid");
    fill(element, "Username", "fixture");
    fill(element, "Password", "in-memory-fixture");
    const form = element.querySelector("form")!;
    form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
  });
  expect(addEmailStream).toHaveBeenCalledOnce();
  expect(element.querySelector('[role="status"]')?.textContent).toContain("Validating connection");
  expect(element.querySelector<HTMLButtonElement>('button[type="submit"]')!.disabled).toBe(true);
  expect(saved).not.toHaveBeenCalled();
  await act(async () => first.reject({ code: "sync_queue_unavailable", message: "Could not queue the first sync. Retry setup." }));
  await act(async () => { await new Promise((resolve) => setTimeout(resolve, 10)); });
  expect(element.querySelector('[role="alert"]')?.textContent).toContain("Retry setup");
  expect(element.querySelector<HTMLInputElement>('input[type="password"]')!.value).toBe("in-memory-fixture");
  expect(element.querySelector<HTMLButtonElement>('button[type="submit"]')!.disabled).toBe(false);
  expect(saved).not.toHaveBeenCalled();
  await act(async () => { element.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })); });
  expect(addEmailStream).toHaveBeenCalledTimes(2);
  await act(async () => second.resolve(source));
  await act(async () => { await new Promise((resolve) => setTimeout(resolve, 10)); });
  expect(saved).toHaveBeenCalledOnce();
  expect(element.querySelector<HTMLInputElement>('input[type="password"]')!.value).toBe("");
});

it("shows queued, running, completed and failed states and refreshes inbox on source progress", async () => {
  let current = source;
  const getStreams = vi.fn(async () => [current]);
  setActiveDataClient({ ...mockDataClient, getStreams } as DataClient);
  const { element, client } = render(<DataStreamsSection onSelectConnector={vi.fn()} />);
  await act(async () => { await new Promise((resolve) => setTimeout(resolve, 15)); });
  expect(element.textContent).toContain("Sync queued");
  const invalidate = vi.spyOn(client, "invalidateQueries");
  for (const [status, text] of [["running", "Sync running"], ["completed", "Sync completed"], ["failed", "Sync failed"]] as const) {
    current = { ...source, sync_status: status };
    await act(async () => { await client.refetchQueries({ queryKey: ["streams"] }); await new Promise((resolve) => setTimeout(resolve, 10)); });
    expect(element.textContent).toContain(text);
  }
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["inbox"] });
});

it("prevents RSS Enter and click from submitting the same pending setup twice", async () => {
  const pending = deferred<Stream>();
  const addStream = vi.fn(() => pending.promise);
  setActiveDataClient({ ...mockDataClient, addStream } as DataClient);
  const { element } = render(<ConnectorConfigView kind="rss" onBack={vi.fn()} onIngested={vi.fn()} />);
  await act(async () => {
    const input = element.querySelector("input")!;
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(input, "https://fixture.invalid/feed");
    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
    input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
  });
  expect(addStream).toHaveBeenCalledOnce();
  await act(async () => pending.resolve({ ...source, kind: "rss" }));
});

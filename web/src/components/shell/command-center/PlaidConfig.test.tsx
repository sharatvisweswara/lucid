// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { mockDataClient, setActiveDataClient } from "@/data";
import type { PlaidSetup } from "@/data/types";
import { PlaidConfig } from "./PlaidConfig";

const opener = vi.hoisted(() => ({ openUrl: vi.fn() }));
vi.mock("@tauri-apps/plugin-opener", () => opener);

const roots: Root[] = [];
function render(node: React.ReactNode) {
  const container = document.createElement("div");
  const root = createRoot(container);
  roots.push(root);document.body.append(container);
  act(() => root.render(<QueryClientProvider client={new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })}>{node}</QueryClientProvider>));
  return container;
}
async function settle() { await act(async () => { await new Promise((r) => setTimeout(r, 25)); }); }
function button(container: HTMLElement, text: string) {
  return Array.from(container.querySelectorAll("button")).find((node) => node.textContent === text)!;
}
const handoff = { id: "setup-fixture", url: "http://backend.test/api/streams/plaid/browser/enroll#fixture-capability", expires_in_seconds: 300 };
const ready: PlaidSetup = { id: handoff.id, status: "select_accounts", stream_id: null, accounts: [
  { id: "acc_checking", name: "Checking", type: "depository", subtype: "checking", currency: "USD", last_four: "1234" },
  { id: "acc_savings", name: "Savings", type: "depository", subtype: "savings", currency: "USD", last_four: "5678" },
  { id: "acc_unsupported", name: "Unsupported", type: "investment", subtype: null, currency: "USD", last_four: null },
] };

describe("Plaid browser and account selection", () => {
  beforeEach(() => {
    (globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
    setActiveDataClient(mockDataClient);
  });
  afterEach(() => {
    act(() => roots.splice(0).forEach((root) => root.unmount()));
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    opener.openUrl.mockReset();
    setActiveDataClient(mockDataClient);
    document.body.innerHTML = "";
  });
  it("explains missing backend setup without exposing credential paths or token inputs", async () => {
    const c = render(<PlaidConfig onIngested={vi.fn()} />);await settle();
    expect(c.textContent).toContain("Configure Plaid on your backend");
    expect(button(c, "Connect a bank").disabled).toBe(true);
    expect(c.querySelector('input[type="password"]')).toBeNull();
  });
  it("starts only one handoff on repeated clicks and never loads Plaid inside the app", async () => {
    let finish!: (value: typeof handoff) => void;
    const start = vi.fn().mockReturnValue(new Promise((resolve) => { finish = resolve; }));
    setActiveDataClient({ ...mockDataClient, getPlaidConfig: async () => ({ configured: true, environment: "sandbox" }), startPlaidSetup: start,
      getPlaidSetup: async () => ({ ...ready, status: "pending", accounts: [] }) });
    const c = render(<PlaidConfig onIngested={vi.fn()} />);await settle();
    act(() => { button(c, "Connect a bank").click();button(c, "Connect a bank").click(); });
    await settle();expect(start).toHaveBeenCalledOnce();
    await act(async () => finish(handoff));await settle();
    expect(c.textContent).toContain("Continue in browser");
    expect(start).toHaveBeenCalledWith({});
    const anchor = c.querySelector<HTMLAnchorElement>("a");
    expect(anchor?.href).toBe(handoff.url);
    expect(anchor?.target).toBe("_blank");
    expect(anchor?.relList.contains("noreferrer")).toBe(true);
    expect(c.textContent).toContain("Sandbox · Simulated bank data");
    expect(document.querySelector('script[src*="plaid.com"]')).toBeNull();
  });
  it("requires an explicit eligible account selection before immediate sync", async () => {
    const activate = vi.fn().mockResolvedValue({ id: "stream-fixture" });
    const done = vi.fn();
    setActiveDataClient({ ...mockDataClient, getPlaidConfig: async () => ({ configured: true, environment: "sandbox" }),
      startPlaidSetup: async () => handoff, getPlaidSetup: async () => ready, activatePlaidSetup: activate });
    const c = render(<PlaidConfig onIngested={done} />);await settle();
    act(() => button(c, "Connect a bank").click());await settle();await settle();
    expect(button(c, "Start sync").disabled).toBe(true);
    const boxes = c.querySelectorAll<HTMLInputElement>('input[type="checkbox"]');
    expect(boxes[2].disabled).toBe(true);
    act(() => boxes[0].click());
    act(() => button(c, "Start sync").click());await settle();
    expect(activate).toHaveBeenCalledExactlyOnceWith(handoff.id, ["acc_checking"]);
    expect(done).toHaveBeenCalledOnce();
  });
  it("renews an expired setup link without discarding the existing attempt", async () => {
    const start = vi.fn().mockResolvedValue(handoff);
    const cancel = vi.fn();
    setActiveDataClient({
      ...mockDataClient,
      getPlaidConfig: async () => ({ configured: true, environment: "sandbox" }),
      startPlaidSetup: start,
      getPlaidSetup: async () => ({ ...ready, status: "expired", accounts: [] }),
      cancelPlaidSetup: cancel,
    });
    const c = render(<PlaidConfig onIngested={vi.fn()} />);
    await settle();
    act(() => button(c, "Connect a bank").click());
    await settle(); await settle();
    act(() => button(c, "Resume connection").click());
    await settle();
    expect(start.mock.calls).toEqual([[{}], [{}]]);
    expect(cancel).not.toHaveBeenCalled();
  });

  it("holds an uncertain exchange until the user deliberately abandons the attempt", async () => {
    const start = vi.fn().mockResolvedValue(handoff);
    const cancel = vi.fn().mockResolvedValue(undefined);
    setActiveDataClient({
      ...mockDataClient,
      getPlaidConfig: async () => ({ configured: true, environment: "sandbox" }),
      startPlaidSetup: start,
      getPlaidSetup: async () => ({ ...ready, status: "failed", accounts: [] }),
      cancelPlaidSetup: cancel,
    });
    const c = render(<PlaidConfig onIngested={vi.fn()} />);
    await settle();
    act(() => button(c, "Connect a bank").click());
    await settle(); await settle();
    expect(c.querySelector('[role="alert"]')?.textContent).toContain("already have created this bank connection");
    expect(start).toHaveBeenCalledOnce();
    act(() => button(c, "Abandon this attempt").click());
    await settle();
    expect(cancel).toHaveBeenCalledExactlyOnceWith(handoff.id);
    expect(button(c, "Connect a bank").disabled).toBe(false);
  });

  it("opens Link in the system browser on desktop and allows retry after opener failure", async () => {
    vi.stubGlobal("__TAURI_INTERNALS__", {});
    opener.openUrl.mockRejectedValueOnce(new Error("private native diagnostic")).mockResolvedValueOnce(undefined);
    setActiveDataClient({
      ...mockDataClient,
      getPlaidConfig: async () => ({ configured: true, environment: "sandbox" }),
      startPlaidSetup: async () => handoff,
      getPlaidSetup: async () => ({ ...ready, status: "pending", accounts: [] }),
    });
    const c = render(<PlaidConfig onIngested={vi.fn()} />);
    await settle();
    act(() => button(c, "Connect a bank").click());
    await settle();
    act(() => button(c, "Continue in browser").click());
    await settle();
    expect(c.querySelector('[role="alert"]')?.textContent).toContain("Could not open your default browser");
    expect(c.textContent).not.toContain("private native diagnostic");
    act(() => button(c, "Continue in browser").click());
    await settle();
    expect(opener.openUrl.mock.calls).toEqual([[handoff.url], [handoff.url]]);
    expect(c.querySelector('[role="alert"]')).toBeNull();
    expect(c.querySelector("iframe, a")).toBeNull();
  });

  it("reconnects the existing stream and retains only still-authorized selections", async () => {
    const start = vi.fn().mockResolvedValue(handoff);
    const activate = vi.fn().mockResolvedValue({ id: "item" });
    setActiveDataClient({
      ...mockDataClient,
      getStreams: vi.fn().mockResolvedValue([
        { id: "item", kind: "plaid", title: "Test Bank", config: { account_ids: ["missing", "acc_checking"] } },
        { id: "archived", kind: "teller", title: "Old connection" },
      ]),
      getPlaidConfig: async () => ({ configured: true, environment: "production" }),
      startPlaidSetup: start,
      getPlaidSetup: async () => ready,
      activatePlaidSetup: activate,
    });
    const c = render(<PlaidConfig onIngested={vi.fn()} />);
    await settle();
    const select = c.querySelector("select")!;
    expect(Array.from(select.options, (option) => option.value)).toEqual(["", "item"]);
    expect(c.textContent).toContain("Production · Real bank data");
    act(() => { select.value = "item"; select.dispatchEvent(new Event("change", { bubbles: true })); });
    act(() => button(c, "Reconnect bank").click());
    await settle();
    await settle();
    expect(start).toHaveBeenCalledExactlyOnceWith({ stream_id: "item" });
    const boxes = c.querySelectorAll<HTMLInputElement>('input[type="checkbox"]');
    expect(boxes[0].checked).toBe(true);
    expect(boxes[1].checked).toBe(false);
    act(() => button(c, "Start sync").click());
    await settle();
    expect(activate).toHaveBeenCalledExactlyOnceWith(handoff.id, ["acc_checking"]);
  });
  it("disables extra tiles at the limit and keeps the selected set editable", async () => {
    const accounts = Array.from({ length: 21 }, (_, i) => ({
      ...ready.accounts[0], id: String(i), name: i ? `Account ${i}` : null, last_four: null, currency: null,
    }));
    const activate = vi.fn().mockResolvedValue({ id: "item" });
    setActiveDataClient({
      ...mockDataClient,
      getPlaidConfig: async () => ({ configured: true, environment: "sandbox" }),
      startPlaidSetup: async () => handoff,
      getPlaidSetup: async () => ({ ...ready, accounts }),
      activatePlaidSetup: activate,
    });
    const container = render(<PlaidConfig onIngested={vi.fn()} />);
    await settle();
    act(() => button(container, "Connect a bank").click());
    await settle(); await settle();
    const tiles = container.querySelectorAll<HTMLLabelElement>("label.plaid-account-tile");
    expect(tiles[0].textContent).toBe("Account");
    for (const tile of Array.from(tiles).slice(0, 20)) act(() => tile.click());
    expect(tiles[20].querySelector("input")?.disabled).toBe(true);
    act(() => tiles[0].click());
    expect(tiles[20].querySelector("input")?.disabled).toBe(false);
    act(() => tiles[20].click());
    act(() => button(container, "Start sync").click());
    await settle();
    expect(activate).toHaveBeenCalledExactlyOnceWith(handoff.id, accounts.slice(1).map((a) => a.id));
  });
});

// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { mockDataClient, setActiveDataClient } from "@/data";
import type { TellerSetup } from "@/data/types";
import { TellerConfig } from "./TellerConfig";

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
const handoff = { id: "setup-fixture", url: "http://backend.test/api/streams/teller/browser/enroll#fixture-capability", expires_in_seconds: 300 };
const ready: TellerSetup = { id: handoff.id, status: "select_accounts", stream_id: null, accounts: [
  { id: "acc_checking", name: "Checking", type: "depository", subtype: "checking", currency: "USD", last_four: "1234", capabilities: { transactions: true, balances: true } },
  { id: "acc_savings", name: "Savings", type: "depository", subtype: "savings", currency: "USD", last_four: "5678", capabilities: { transactions: true, balances: true } },
  { id: "acc_unsupported", name: "Unsupported", type: "investment", subtype: null, currency: "USD", last_four: null, capabilities: { transactions: false, balances: true } },
] };

describe("Teller browser and account selection", () => {
  beforeEach(() => {
    (globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
    setActiveDataClient(mockDataClient);
  });
  afterEach(() => {
    act(() => roots.splice(0).forEach((root) => root.unmount()));
    vi.restoreAllMocks();setActiveDataClient(mockDataClient);document.body.innerHTML = "";
  });
  it("explains missing backend setup without exposing credential paths or token inputs", async () => {
    const c = render(<TellerConfig onIngested={vi.fn()} />);await settle();
    expect(c.textContent).toContain("Teller needs setup on your backend");
    expect(button(c, "Connect a bank").disabled).toBe(true);
    expect(c.querySelector('input[type="password"]')).toBeNull();
  });
  it("starts only one handoff on repeated clicks and never loads Teller inside the app", async () => {
    let finish!: (value: typeof handoff) => void;
    const start = vi.fn().mockReturnValue(new Promise((resolve) => { finish = resolve; }));
    setActiveDataClient({ ...mockDataClient, getTellerConfig: async () => ({ configured: true }), startTellerSetup: start,
      getTellerSetup: async () => ({ ...ready, status: "pending", accounts: [] }) });
    const c = render(<TellerConfig onIngested={vi.fn()} />);await settle();
    act(() => { button(c, "Connect a bank").click();button(c, "Connect a bank").click(); });
    await settle();expect(start).toHaveBeenCalledOnce();
    await act(async () => finish(handoff));await settle();
    expect(c.textContent).toContain("Continue in browser");
    expect(document.querySelector('script[src*="teller.io"]')).toBeNull();
  });
  it("requires an explicit eligible account selection before immediate sync", async () => {
    const activate = vi.fn().mockResolvedValue({ id: "stream-fixture" });
    const done = vi.fn();
    setActiveDataClient({ ...mockDataClient, getTellerConfig: async () => ({ configured: true }),
      startTellerSetup: async () => handoff, getTellerSetup: async () => ready, activateTellerSetup: activate });
    const c = render(<TellerConfig onIngested={done} />);await settle();
    act(() => button(c, "Connect a bank").click());await settle();await settle();
    expect(button(c, "Start sync").disabled).toBe(true);
    const boxes = c.querySelectorAll<HTMLInputElement>('input[type="checkbox"]');
    expect(boxes[2].disabled).toBe(true);
    act(() => boxes[0].click());
    act(() => button(c, "Start sync").click());await settle();
    expect(activate).toHaveBeenCalledExactlyOnceWith(handoff.id, ["acc_checking"]);
    expect(done).toHaveBeenCalledOnce();
  });
  it("can start again after API restart expires the handoff", async () => {
    setActiveDataClient({ ...mockDataClient, getTellerConfig: async () => ({ configured: true }),
      startTellerSetup: async () => handoff, getTellerSetup: async () => ({ ...ready, status: "expired", accounts: [] }),
      cancelTellerSetup: vi.fn().mockRejectedValue(new Error("Connection attempt not found")) });
    const c = render(<TellerConfig onIngested={vi.fn()} />);await settle();
    act(() => button(c, "Connect a bank").click());await settle();await settle();
    act(() => button(c, "Start again").click());await settle();
    expect(button(c, "Connect a bank").disabled).toBe(false);
  });
});

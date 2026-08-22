// @vitest-environment jsdom

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { mockDataClient, setActiveDataClient } from "@/data";
import type { DataClient, Stream } from "@/data";
import { ConnectorConfigView } from "./ConnectorConfigView";

function render(node: React.ReactNode) {
  const container = document.createElement("div");
  const root: Root = createRoot(container);
  document.body.append(container);
  act(() => {
    root.render(<QueryClientProvider client={new QueryClient()}>{node}</QueryClientProvider>);
  });
  return { container, root };
}

function setInputValue(input: HTMLInputElement, value: string) {
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set;
  setter?.call(input, value);
  input.dispatchEvent(new Event("input", { bubbles: true }));
}

const pendingSlackStream: Stream = {
  id: "slack-stream",
  kind: "slack",
  mode: "capture",
  url: "slack://workspace",
  title: "Slack workspace",
  enabled: false,
  poll_interval_seconds: 900,
  last_polled_at: null,
  last_success_at: null,
  consecutive_failures: 0,
  last_error: null,
  created_at: "2026-08-01T00:00:00Z",
  config: {},
};

describe("Slack connector setup", () => {
  beforeEach(() => {
    (globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
    setActiveDataClient(mockDataClient);
  });

  afterEach(() => {
    vi.restoreAllMocks();
    document.body.innerHTML = "";
  });

  function setup(selectSlackChannels = vi.fn().mockResolvedValue(pendingSlackStream)) {
    setActiveDataClient({
      ...mockDataClient,
      getStreams: vi.fn().mockResolvedValue([pendingSlackStream]),
      selectSlackChannels,
    } as DataClient);
    const rendered = render(<ConnectorConfigView kind="slack" onBack={vi.fn()} onIngested={vi.fn()} />);
    return { ...rendered, selectSlackChannels };
  }

  async function waitForStreams(container: HTMLElement) {
    await act(async () => {
      for (let attempt = 0; attempt < 10 && !container.querySelector('input[placeholder="C01234567, C07654321"]'); attempt += 1) {
        await new Promise((resolve) => setTimeout(resolve, 5));
      }
    });
  }

  function activateButton(container: HTMLElement) {
    return Array.from(container.querySelectorAll<HTMLButtonElement>("button")).find((button) =>
      button.textContent?.includes("Activate snapshots"),
    )!;
  }

  it("shows an accessible validation message and keeps activation disabled for zero IDs", async () => {
    const { container } = setup();
    await waitForStreams(container);

    expect(container.querySelector('[role="alert"]')?.textContent).toContain("between one and three");
    expect(activateButton(container).disabled).toBe(true);
  });

  it.each([
    ["one", " C01234567 ", ["C01234567"]],
    ["three", "C01234567, C07654321, C09876543", ["C01234567", "C07654321", "C09876543"]],
  ])("accepts %s deduplicated channel IDs", async (_label, value, expected) => {
    const { container, selectSlackChannels } = setup();
    await waitForStreams(container);
    const input = container.querySelector<HTMLInputElement>('input[placeholder="C01234567, C07654321"]')!;

    await act(async () => {
      setInputValue(input, value);
      activateButton(container).click();
      await new Promise((resolve) => setTimeout(resolve, 0));
    });

    expect(container.querySelector('[role="alert"]')).toBeNull();
    expect(selectSlackChannels).toHaveBeenCalledWith("slack-stream", { channel_ids: expected });
  });

  it("rejects four unique IDs with an accessible message and no request", async () => {
    const { container, selectSlackChannels } = setup();
    await waitForStreams(container);
    const input = container.querySelector<HTMLInputElement>('input[placeholder="C01234567, C07654321"]')!;

    await act(async () => setInputValue(input, "C1, C2, C3, C4"));

    expect(container.querySelector('[role="alert"]')?.textContent).toContain("between one and three");
    expect(activateButton(container).disabled).toBe(true);
    expect(selectSlackChannels).not.toHaveBeenCalled();
  });

  it("focuses Slack API failures in an accessible alert", async () => {
    const selectSlackChannels = vi.fn().mockRejectedValue({ code: "SLACK_ERROR", message: "Slack rejected the channel selection" });
    const { container } = setup(selectSlackChannels);
    await waitForStreams(container);
    const input = container.querySelector<HTMLInputElement>('input[placeholder="C01234567, C07654321"]')!;

    await act(async () => {
      setInputValue(input, "C01234567");
      activateButton(container).click();
      await new Promise((resolve) => setTimeout(resolve, 0));
      await new Promise((resolve) => setTimeout(resolve, 0));
    });

    const alerts = Array.from(container.querySelectorAll('[role="alert"]'));
    const alert = alerts.find((item) => item.textContent?.includes("Slack rejected"));
    expect(alert).toBeTruthy();
    expect(document.activeElement).toBe(alert);
  });
});

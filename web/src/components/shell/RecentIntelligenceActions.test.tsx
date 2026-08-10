// @vitest-environment jsdom

import { act, type ComponentProps } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { RecentIntelligenceItem } from "@/data/types";
import { RecentIntelligenceActions } from "./RecentIntelligenceActions";
import { buildChatContinuationMessage } from "./recentIntelligenceActionContext";

const readyAsk: RecentIntelligenceItem = {
  id: "ask-1",
  mode: "ask",
  query: "What changed this week?",
  preview: "The weekly report highlights three changes.",
  status: "ready",
  updated_at: "2026-08-10T00:00:00Z",
};

describe("RecentIntelligenceActions", () => {
  let container: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    (globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
    container = document.createElement("div");
    document.body.append(container);
    root = createRoot(container);
  });

  afterEach(async () => {
    await act(async () => root.unmount());
    container.remove();
    vi.restoreAllMocks();
  });

  function render(
    item: RecentIntelligenceItem = readyAsk,
    props: Partial<ComponentProps<typeof RecentIntelligenceActions>> = {},
  ) {
    const onAskAgain = vi.fn();
    const onContinueAsChat = vi.fn();
    act(() => {
      root.render(
        <RecentIntelligenceActions
          item={item}
          onAskAgain={onAskAgain}
          onContinueAsChat={onContinueAsChat}
          {...props}
        />,
      );
    });
    return { onAskAgain, onContinueAsChat };
  }

  it("offers labelled rerun and chat continuation controls for ready Ask entries", async () => {
    const { onAskAgain, onContinueAsChat } = render();
    const askAgain = container.querySelector<HTMLButtonElement>('button[aria-label="Ask again: What changed this week?"]');
    const continueAsChat = container.querySelector<HTMLButtonElement>('button[aria-label="Continue as chat: What changed this week?"]');

    expect(askAgain).not.toBeNull();
    expect(continueAsChat).not.toBeNull();

    await act(async () => {
      askAgain!.dispatchEvent(new MouseEvent("click", { bubbles: true }));
      continueAsChat!.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    });

    expect(onAskAgain).toHaveBeenCalledWith(readyAsk);
    expect(onContinueAsChat).toHaveBeenCalledWith(readyAsk);
  });

  it("keeps the prior query and result preview in the chat continuation context", () => {
    expect(buildChatContinuationMessage(readyAsk)).toContain("Original query: What changed this week?");
    expect(buildChatContinuationMessage(readyAsk)).toContain(
      "Prior result context: The weekly report highlights three changes.",
    );
  });

  it("keeps retry available for a failed Search entry but withholds chat continuation", () => {
    render({ ...readyAsk, mode: "search", status: "failed" });

    expect(container.textContent).toContain("Ask again");
    expect(container.textContent).not.toContain("Continue as chat");
  });

  it("does not offer actions for chat or still-running history items", () => {
    render({ ...readyAsk, mode: "chat" });
    expect(container.querySelector("button")).toBeNull();

    render({ ...readyAsk, status: "processing" });
    expect(container.querySelector("button")).toBeNull();
  });

  it("prevents duplicate submissions and gives action-specific feedback", () => {
    render(readyAsk, { askingAgain: true, error: "Couldn't ask again. Try again." });

    const askAgain = container.querySelector<HTMLButtonElement>('button[aria-label="Ask again: What changed this week?"]');
    expect(askAgain?.disabled).toBe(true);
    expect(askAgain?.textContent).toContain("Asking again…");
    expect(container.querySelector('[role="alert"]')?.textContent).toContain("Couldn't ask again. Try again.");
  });
});

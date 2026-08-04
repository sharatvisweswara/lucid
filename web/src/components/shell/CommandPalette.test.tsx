// @vitest-environment jsdom

import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CommandPalette } from "./CommandPalette";

(globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}

globalThis.ResizeObserver = ResizeObserverStub as typeof ResizeObserver;
HTMLElement.prototype.scrollIntoView = vi.fn();

const mocks = {
  navigate: vi.fn(),
  search: {} as Record<string, string | undefined>,
};

vi.mock("@tanstack/react-router", () => ({
  useNavigate: () => mocks.navigate,
  useSearch: () => mocks.search,
}));

vi.mock("@/components/ui/dialog", () => ({
  Dialog: ({ children }: { children: React.ReactNode }) => <>{children}</>,
  DialogContent: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
}));

function renderPalette(props: Partial<React.ComponentProps<typeof CommandPalette>> = {}) {
  const container = document.createElement("div");
  const root: Root = createRoot(container);
  const onOpenChange = vi.fn();
  const onArchiveSelected = vi.fn();
  const onReprocessSelected = vi.fn();
  document.body.appendChild(container);

  act(() => {
    root.render(
      <CommandPalette
        open
        onOpenChange={onOpenChange}
        selectedDocument={{ id: "failed-doc", title: "Broken import", status: "failed" }}
        canArchiveSelected
        archivePending={false}
        onArchiveSelected={onArchiveSelected}
        onReprocessSelected={onReprocessSelected}
        {...props}
      />,
    );
  });

  return { container, root, onArchiveSelected, onOpenChange, onReprocessSelected };
}

function select(container: HTMLElement, label: string) {
  const item = Array.from(container.querySelectorAll("[cmdk-item]"))
    .find((element) => element.textContent?.includes(label));
  expect(item).toBeDefined();
  act(() => item!.dispatchEvent(new MouseEvent("click", { bubbles: true })));
}

describe("CommandPalette contextual actions", () => {
  afterEach(() => {
    document.body.innerHTML = "";
    mocks.navigate.mockReset();
    mocks.search = {};
  });

  it("runs archive and reprocess only when the selected document is eligible", () => {
    const view = renderPalette();

    select(view.container, "Archive selected");
    select(view.container, "Reprocess selected");

    expect(view.onArchiveSelected).toHaveBeenCalledOnce();
    expect(view.onReprocessSelected).toHaveBeenCalledOnce();
    expect(view.onOpenChange).toHaveBeenCalledWith(false);
  });

  it("opens a selected-document ask and the Theme settings tab", () => {
    const view = renderPalette();

    select(view.container, "Ask about selected content");
    select(view.container, "Open theme settings");

    expect(mocks.navigate).toHaveBeenNthCalledWith(1, {
      to: "/intelligence",
      search: {
        mode: "ask",
        q: "What should I know about “Broken import”?",
        selected: "failed-doc",
      },
    });
    expect(mocks.navigate).toHaveBeenNthCalledWith(2, {
      to: "/settings",
      search: { tab: "appearance" },
    });
  });

  it("omits selected-document actions when no selected document is available", () => {
    const view = renderPalette({ selectedDocument: null, canArchiveSelected: false });

    expect(view.container.textContent).not.toContain("Archive selected");
    expect(view.container.textContent).not.toContain("Reprocess selected");
    expect(view.container.textContent).not.toContain("Ask about selected content");
    expect(view.container.textContent).toContain("Open theme settings");
  });
});

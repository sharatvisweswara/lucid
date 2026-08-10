// @vitest-environment jsdom

import { act, type ComponentProps } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { SavedInboxViews } from "./SavedInboxViews";
import type { SavedInboxView, SavedInboxViewFilters } from "./savedViews";

const filters: SavedInboxViewFilters = { segment: "all", triage: "urgent", stream: "stream-1" };
const view: SavedInboxView = {
  id: "view-1",
  name: "Urgent work",
  filters,
  createdAt: 1,
  updatedAt: 1,
};

describe("SavedInboxViews", () => {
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
  });

  function render(props: Partial<ComponentProps<typeof SavedInboxViews>> = {}) {
    const onRestore = vi.fn();
    const onRename = vi.fn(() => ({ ok: true as const, view }));
    const onDelete = vi.fn(() => true);
    act(() => {
      root.render(
        <SavedInboxViews
          views={[view]}
          activeFilters={filters}
          availableStreamIds={new Set(["stream-1"])}
          collapsed={false}
          onRestore={onRestore}
          onRename={onRename}
          onDelete={onDelete}
          {...props}
        />,
      );
    });
    return { onRestore, onRename, onDelete };
  }

  it("marks the matching view active and restores it with a keyboard-accessible button", () => {
    const { onRestore } = render();
    const restore = container.querySelector<HTMLButtonElement>('button[aria-current="page"]');
    expect(restore?.textContent).toContain("Urgent work");

    act(() => restore!.click());
    expect(onRestore).toHaveBeenCalledWith(filters);
  });

  it("omits a stream that no longer exists instead of navigating to a broken filter", () => {
    const { onRestore } = render({ availableStreamIds: new Set() });
    act(() => container.querySelector<HTMLButtonElement>('button[aria-current="page"]')!.click());

    expect(onRestore).toHaveBeenCalledWith({ segment: "all", triage: "urgent" });
  });

  it("supports rename and delete controls without changing collapsed rail layout", () => {
    const { onDelete } = render();
    act(() => container.querySelector<HTMLButtonElement>('button[aria-label="Rename saved view Urgent work"]')!.click());
    expect(container.querySelector('input[aria-label="Rename saved view Urgent work"]')).not.toBeNull();
    act(() => {
      Array.from(container.querySelectorAll<HTMLButtonElement>("button"))
        .find((button) => button.textContent === "Cancel")
        ?.click();
    });

    act(() => container.querySelector<HTMLButtonElement>('button[aria-label="Delete saved view Urgent work"]')!.click());
    expect(onDelete).toHaveBeenCalledWith("view-1");

    render({ collapsed: true });
    expect(container.querySelector('button[aria-label="Saved view: Urgent work"]')).not.toBeNull();
    expect(container.textContent).not.toContain("Saved views");
  });
});

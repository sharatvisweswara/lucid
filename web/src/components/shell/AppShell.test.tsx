// @vitest-environment jsdom

import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppShell } from "./AppShell";

const mocks = vi.hoisted(() => ({
  selectedId: "doc-1" as string | null,
  setSelected: vi.fn(),
}));

vi.mock("@/data/hooks", () => ({
  useArchiveInboxItem: () => ({ mutate: vi.fn(), isPending: false }),
  useDocument: () => ({ data: null }),
  useInbox: () => ({ data: { items: [] } }),
  useReprocessDocument: () => ({ mutate: vi.fn() }),
}));

vi.mock("@/hooks/useSelection", () => ({
  useSelectedId: () => mocks.selectedId,
  useSetSelectedId: () => mocks.setSelected,
}));

vi.mock("./LeftRail", () => ({
  LeftRail: () => <nav data-testid="left-rail" />,
}));
vi.mock("./TopBar", () => ({
  TopBar: () => <header data-testid="top-bar" />,
}));
vi.mock("./ResizeHandle", () => ({
  ResizeHandle: ({ ariaLabel }: { ariaLabel: string }) => (
    <div role="separator" aria-label={ariaLabel} />
  ),
}));
vi.mock("@/components/detail/ItemDetailPane", () => ({
  ItemDetailPane: ({ onClose }: { onClose?: () => void }) => (
    <div>
      Reader
      {onClose ? <button onClick={onClose}>Back to list</button> : null}
    </div>
  ),
}));
vi.mock("./CommandPalette", () => ({ CommandPalette: () => null }));
vi.mock("./CommandCenter", () => ({ CommandCenter: () => null }));
vi.mock("./KeyboardHelp", () => ({ KeyboardHelp: () => null }));

function setViewport(width: number) {
  Object.defineProperty(window, "innerWidth", { configurable: true, writable: true, value: width });
}

async function renderShell() {
  const container = document.createElement("div");
  document.body.appendChild(container);
  let root: Root | null = createRoot(container);
  await act(async () => {
    root!.render(
      <AppShell title="Library" detailMode="library">
        <div>Document list</div>
      </AppShell>,
    );
  });
  return {
    container,
    unmount: async () => {
      await act(async () => root?.unmount());
      root = null;
      container.remove();
    },
  };
}

describe("AppShell narrow detail takeover", () => {
  beforeEach(() => {
    (globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT?: boolean })
      .IS_REACT_ACT_ENVIRONMENT = true;
    window.localStorage.clear();
    window.localStorage.setItem("hermione-detail-width", "612");
    mocks.selectedId = "doc-1";
    mocks.setSelected.mockReset();
  });

  afterEach(() => {
    document.body.innerHTML = "";
  });

  it("uses the available content width below 820px and restores the stored desktop width", async () => {
    setViewport(390);
    const view = await renderShell();
    const main = view.container.querySelector("main")!;
    const aside = view.container.querySelector("aside")!;

    expect(main.classList.contains("hidden")).toBe(true);
    expect(aside.style.width).toBe("");
    expect(aside.className).toContain("w-0");
    expect(aside.className).toContain("flex-1");
    expect(view.container.querySelector('[aria-label="Resize detail panel"]')).toBeNull();

    await act(async () =>
      view.container.querySelector<HTMLButtonElement>("button")!.click(),
    );
    expect(mocks.setSelected).toHaveBeenCalledWith(null);

    await act(async () => {
      setViewport(1200);
      window.dispatchEvent(new Event("resize"));
    });
    expect(main.classList.contains("hidden")).toBe(false);
    expect(aside.style.width).toBe("612px");
    expect(view.container.querySelector('[aria-label="Resize detail panel"]')).not.toBeNull();
    expect(window.localStorage.getItem("hermione-detail-width")).toBe("612");
    await view.unmount();
  });

  it("omits the detail pane on a narrow viewport until a document is selected", async () => {
    setViewport(390);
    mocks.selectedId = null;
    const view = await renderShell();

    expect(view.container.querySelector("aside")).toBeNull();
    expect(view.container.querySelector("main")?.classList.contains("hidden")).toBe(false);
    await view.unmount();
  });
});

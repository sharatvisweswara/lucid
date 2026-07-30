// @vitest-environment jsdom

import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { useInboxMultiSelection } from "./useInboxMultiSelection";

function renderHook<T>(hook: () => T): { getValue: () => T; rerender: (hook: () => T) => void; unmount: () => Promise<void> } {
  let value: T | null = null;
  const container = document.createElement("div");
  const root: Root = createRoot(container);
  document.body.appendChild(container);
  let currentHook = hook;
  function Probe() {
    value = currentHook();
    return null;
  }
  const render = (nextHook: () => T) => {
    currentHook = nextHook;
    act(() => root.render(<Probe />));
  };
  render(hook);
  return {
    getValue: () => value as T,
    rerender: render,
    unmount: async () => {
      await act(async () => root.unmount());
      container.remove();
    },
  };
}

describe("useInboxMultiSelection", () => {
  beforeEach(() => {
    (globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  });

  afterEach(() => {
    document.body.innerHTML = "";
  });

  it("uses x-style toggles as the range anchor and adds an inclusive range", async () => {
    const harness = renderHook(() => useInboxMultiSelection(["a", "b", "c", "d"]));
    act(() => harness.getValue().toggle("b"));
    act(() => harness.getValue().selectRange("d"));

    expect([...harness.getValue().ids]).toEqual(["b", "c", "d"]);
    expect(harness.getValue().anchorId).toBe("b");
    await harness.unmount();
  });

  it("reconciles stale marks and anchor when a filter changes", async () => {
    const harness = renderHook(() => useInboxMultiSelection(["a", "b", "c"]));
    act(() => harness.getValue().toggle("b"));
    act(() => harness.getValue().toggle("c"));
    harness.rerender(() => useInboxMultiSelection(["a", "b"]));

    expect([...harness.getValue().ids]).toEqual(["b"]);
    expect(harness.getValue().anchorId).toBeNull();
    await harness.unmount();
  });
});

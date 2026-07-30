// @vitest-environment jsdom

import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useKeyboardNav } from "./useKeyboardNav";

function Probe({ onMark }: { onMark: () => void }) {
  useKeyboardNav({ onMark });
  return <input aria-label="Filter inbox" />;
}

describe("useKeyboardNav", () => {
  let container: HTMLDivElement;

  beforeEach(() => {
    (globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
    container = document.createElement("div");
    document.body.appendChild(container);
  });

  afterEach(() => {
    document.body.innerHTML = "";
  });

  it("marks on x outside inputs but leaves text entry untouched", () => {
    const onMark = vi.fn();
    const root = createRoot(container);
    act(() => root.render(<Probe onMark={onMark} />));

    act(() => window.dispatchEvent(new KeyboardEvent("keydown", { key: "x", bubbles: true })));
    expect(onMark).toHaveBeenCalledTimes(1);

    const input = container.querySelector("input")!;
    act(() => input.dispatchEvent(new KeyboardEvent("keydown", { key: "x", bubbles: true })));
    expect(onMark).toHaveBeenCalledTimes(1);

    act(() => root.unmount());
  });
});

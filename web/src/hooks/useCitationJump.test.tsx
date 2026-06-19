// @vitest-environment jsdom

import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import {
  clearCitationJump,
  requestCitationJump,
  useCitationJump,
} from "@/hooks/useCitationJump";
import type { CitedChunk } from "@/data/types";

const chunk: CitedChunk = {
  document_id: "doc-1",
  title: "Title",
  summary: "",
  chunk_id: 7,
  section_path: "Key takeaways",
  page: 2,
  order: 1,
  text: "Reciprocal rank fusion is effective.",
};

function renderHook<T>(hook: () => T): {
  getValue: () => T;
  unmount: () => Promise<void>;
} {
  let value: T | null = null;
  const container = document.createElement("div");
  const root: Root = createRoot(container);
  document.body.appendChild(container);
  function Probe() {
    value = hook();
    return null;
  }
  act(() => {
    root.render(<Probe />);
  });
  return {
    getValue: () => value as T,
    unmount: async () => {
      await act(async () => {
        root.unmount();
      });
      container.remove();
    },
  };
}

describe("useCitationJump", () => {
  beforeEach(() => {
    (globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
    clearCitationJump();
  });

  afterEach(() => {
    clearCitationJump();
    document.body.innerHTML = "";
  });

  it("records a citation target then clears it after the detail pane consumes it", async () => {
    const harness = renderHook(() => useCitationJump());

    expect(harness.getValue().target).toBeNull();

    act(() => harness.getValue().jump(chunk));
    expect(harness.getValue().target).toEqual(chunk);

    act(() => harness.getValue().clear());
    expect(harness.getValue().target).toBeNull();

    await harness.unmount();
  });

  it("clearCitationJump is a no-op when nothing is pending", () => {
    clearCitationJump();
    const harness = renderHook(() => useCitationJump());
    expect(harness.getValue().target).toBeNull();
  });

  it("requestCitationJump notifies subscribers without a hook present", async () => {
    const harness = renderHook(() => useCitationJump());
    act(() => requestCitationJump(chunk));
    expect(harness.getValue().target).toEqual(chunk);
    act(() => clearCitationJump());
    expect(harness.getValue().target).toBeNull();
    await harness.unmount();
  });
});

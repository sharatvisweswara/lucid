// @vitest-environment jsdom

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { mockDataClient, setActiveDataClient } from "./index";
import { useArchiveInboxItems, useUnarchiveInboxItems } from "./hooks";

function renderHook<T>(hook: () => T, queryClient: QueryClient): {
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
    root.render(
      <QueryClientProvider client={queryClient}>
        <Probe />
      </QueryClientProvider>,
    );
  });

  return {
    getValue: () => value as T,
    unmount: async () => {
      await act(async () => root.unmount());
      container.remove();
    },
  };
}

describe("inbox batch mutations", () => {
  beforeEach(() => {
    (globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
    setActiveDataClient(mockDataClient);
  });

  afterEach(() => {
    vi.restoreAllMocks();
    document.body.innerHTML = "";
  });

  it.each([
    ["archive", useArchiveInboxItems, "archiveInboxItems"],
    ["unarchive", useUnarchiveInboxItems, "unarchiveInboxItems"],
  ] as const)("invalidates all inbox queries after a successful batch %s", async (_action, hook, method) => {
    const queryClient = new QueryClient();
    const invalidateQueries = vi.spyOn(queryClient, "invalidateQueries");
    vi.spyOn(mockDataClient, method).mockResolvedValue(["doc-1", "doc-2"]);
    const harness = renderHook(hook, queryClient);

    await act(async () => {
      await harness.getValue().mutateAsync(["doc-1", "doc-2"]);
    });

    expect(invalidateQueries).toHaveBeenCalledTimes(1);
    expect(invalidateQueries).toHaveBeenCalledWith({ queryKey: ["inbox"] });
    await harness.unmount();
  });
});

// @vitest-environment jsdom

import { act, type ComponentProps } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import type { CitedChunk } from "@/data/types";
import { formatAnswerMarkdown } from "./answerMarkdown";
import { AskResult } from "./AskResult";

const citations: CitedChunk[] = [
  {
    document_id: "doc one",
    title: "Research [notes]",
    summary: "A useful summary.",
  },
  { document_id: "doc-2", title: "Second source", summary: "" },
];

const reactTestEnvironment = globalThis as typeof globalThis & {
  IS_REACT_ACT_ENVIRONMENT?: boolean;
};

describe("formatAnswerMarkdown", () => {
  it("keeps the answer as Markdown and appends linked citations", () => {
    expect(formatAnswerMarkdown("A **grounded** answer.", citations)).toBe(
      "A **grounded** answer.\n\n## Sources\n\n1. [Research \\[notes\\]](/intelligence?selected=doc%20one) — A useful summary.\n2. [Second source](/intelligence?selected=doc-2)",
    );
  });

  it("omits the sources section when no citations are available", () => {
    expect(formatAnswerMarkdown("A complete answer.\n", [])).toBe("A complete answer.");
  });
});

describe("AskResult copy action", () => {
  let container!: HTMLDivElement;
  let root!: Root;

  beforeAll(() => {
    reactTestEnvironment.IS_REACT_ACT_ENVIRONMENT = true;
  });

  afterAll(() => {
    reactTestEnvironment.IS_REACT_ACT_ENVIRONMENT = false;
  });

  afterEach(async () => {
    await act(async () => root.unmount());
    container.remove();
  });

  function render(props: Partial<ComponentProps<typeof AskResult>> = {}) {
    container = document.createElement("div");
    document.body.append(container);
    root = createRoot(container);
    act(() => {
      root.render(
        <AskResult
          answer="A complete answer."
          citations={citations}
          selectedId={null}
          onSelectCitation={vi.fn()}
          {...props}
        />,
      );
    });
  }

  it("does not offer copying when the completed answer is empty", () => {
    render({ answer: "   " });

    expect(container.textContent).toContain("No answer was generated");
    expect(container.querySelector("button")).toBeNull();
  });

  it("copies the formatted answer and confirms success", async () => {
    const writeToClipboard = vi.fn().mockResolvedValue(undefined);
    render({ writeToClipboard });

    await act(async () => {
      container.querySelector("button")!.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    });

    expect(writeToClipboard).toHaveBeenCalledWith(formatAnswerMarkdown("A complete answer.", citations));
    expect(container.textContent).toContain("Copied as Markdown.");
  });

  it("shows actionable feedback when clipboard access fails", async () => {
    render({ writeToClipboard: vi.fn().mockRejectedValue(new Error("denied")) });

    await act(async () => {
      container.querySelector("button")!.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    });

    expect(container.textContent).toContain("Couldn’t copy answer. Try again.");
  });
});

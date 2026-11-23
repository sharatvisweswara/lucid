// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { TriageExplanation } from "@/components/shared/TriageExplanation";

(globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
let root: Root;
let container: HTMLDivElement;
beforeEach(() => {
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});
afterEach(async () => {
  await act(async () => root.unmount());
  container.remove();
});

async function openExplanation() {
  const trigger = container.querySelector("button")!;
  await act(async () => trigger.click());
  return document.querySelector('[role="dialog"]')!;
}

describe("TriageExplanation", () => {
  it("opens outside the clipped row and keeps explanation interactions from selecting it", async () => {
    const selectRow = vi.fn();
    const rowKey = vi.fn();
    await act(async () => root.render(
      <div style={{ overflow: "hidden" }} onClick={selectRow} onKeyDown={rowKey}>
        <TriageExplanation labels={["needs-reply"]} classifierScore={0.83} decidedByRule="classifier:needs_reply" />
      </div>,
    ));
    expect(container.querySelector("button")?.getAttribute("aria-label")).toBe("Why this item has triage labels: Needs reply");
    expect(document.querySelector('[role="dialog"]')).toBeNull();
    const panel = await openExplanation();
    expect(container.contains(panel)).toBe(false);
    expect(panel.textContent).toContain("Needs reply");
    expect(panel.textContent).toContain("83%");
    expect(panel.textContent).toContain("classifier:needs_reply");
    await act(async () => {
      panel.dispatchEvent(new MouseEvent("click", { bubbles: true }));
      panel.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
    });
    expect(selectRow).not.toHaveBeenCalled();
    expect(rowKey).not.toHaveBeenCalled();
    await act(async () => panel.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })));
    expect(document.querySelector('[role="dialog"]')).toBeNull();
    await vi.waitFor(() => expect(document.activeElement).toBe(container.querySelector("button")));
  });

  it("shows an honest explanation when labels exist without recorded rationale", async () => {
    await act(async () => root.render(<TriageExplanation labels={["informational"]} />));
    const panel = await openExplanation();
    expect(panel.textContent).toContain("Classifier rationale unavailable");
    expect(panel.textContent).toContain("no score or matched rule was recorded");
  });

  it("does not render an explanation trigger without labels or rationale data", async () => {
    await act(async () => root.render(<TriageExplanation labels={[]} />));
    expect(container.innerHTML).toBe("");
  });
});

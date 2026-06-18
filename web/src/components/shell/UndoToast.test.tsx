import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { UndoToast } from "./UndoToast";

describe("UndoToast", () => {
  it("renders the action message and an Undo affordance", () => {
    const html = renderToStaticMarkup(
      <UndoToast message="Archived" onUndo={vi.fn()} onDismiss={vi.fn()} />,
    );

    expect(html).toContain("Archived");
    expect(html).toContain("Undo");
  });

  it("exposes the 'u' keyboard hint alongside the Undo action", () => {
    const html = renderToStaticMarkup(
      <UndoToast message="Rejected" onUndo={vi.fn()} onDismiss={vi.fn()} />,
    );

    expect(html).toContain("Rejected");
    expect(html).toMatch(/<kbd[^>]*>u<\/kbd>/);
  });
});

import { describe, expect, it } from "vitest";
import { stripDuplicateLeadingTitle } from "@/lib/utils";

describe("stripDuplicateLeadingTitle", () => {
  it("removes a leading h1 when it matches the document title", () => {
    const markdown = "# Apollo Project Field Research\n\nBody paragraph.\n\n## Findings";

    expect(stripDuplicateLeadingTitle(markdown, "Apollo Project Field Research")).toBe(
      "Body paragraph.\n\n## Findings",
    );
  });

  it("keeps the markdown when the leading h1 differs from the document title", () => {
    const markdown = "# Different Title\n\nBody paragraph.";

    expect(stripDuplicateLeadingTitle(markdown, "Apollo Project Field Research")).toBe(markdown);
  });

  it("keeps the markdown when there is no leading h1", () => {
    const markdown = "Body paragraph.\n\n## Findings";

    expect(stripDuplicateLeadingTitle(markdown, "Apollo Project Field Research")).toBe(markdown);
  });
});

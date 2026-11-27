import { describe, expect, it } from "vitest";
import { stripDuplicateLeadingTitle, unescapeMarkdown } from "@/lib/utils";

describe("plain-text title decoding", () => {
  it("decodes HTML entities and Markdown escapes without interpreting HTML", () => {
    expect(unescapeMarkdown("We&#x27;re updating our website Terms of Service"))
      .toBe("We're updating our website Terms of Service");
    expect(unescapeMarkdown("Research &amp; development &#39;notes&#39; &rsquo;"))
      .toBe("Research & development 'notes' ’");
    expect(unescapeMarkdown(String.raw`C\# and \[notes\]`)).toBe("C# and [notes]");
    expect(unescapeMarkdown("&lt;img src=x onerror=alert(1)&gt;"))
      .toBe("<img src=x onerror=alert(1)>");
  });
});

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

  it.each(["#", "##", "###", "######"])("compares decoded %s titles", (heading) => {
    const title = "We&#x27;re updating our website Terms of Service";
    const body = `${heading} We're updating our website Terms of Service\n\nImportant details.`;
    expect(stripDuplicateLeadingTitle(body, title)).toBe("Important details.");
  });

  it("handles a heading-only summary and preserves different section headings", () => {
    expect(stripDuplicateLeadingTitle("## Same title", "Same title")).toBe("");
    expect(stripDuplicateLeadingTitle("## Key changes\n\nDetails.", "Different title"))
      .toBe("## Key changes\n\nDetails.");
    expect(stripDuplicateLeadingTitle("Intro.\n\n## Same title", "Same title"))
      .toBe("Intro.\n\n## Same title");
  });
});

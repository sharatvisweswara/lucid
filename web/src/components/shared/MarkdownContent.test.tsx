import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { MarkdownContent } from "@/components/shared/MarkdownContent";

describe("MarkdownContent", () => {
  it("renders markdown links and bullet lists as HTML", () => {
    const html = renderToStaticMarkup(
      <MarkdownContent content={"See [Example](https://example.com)\n\n- First\n- Second"} />,
    );

    expect(html).toContain('<a href="https://example.com">Example</a>');
    expect(html).toContain("<ul>");
    expect(html).toContain("<li>First</li>");
    expect(html).toContain("<li>Second</li>");
  });

  it("stamps slugified ids on headings so citation jumps can resolve them", () => {
    const html = renderToStaticMarkup(
      <MarkdownContent content={"# Hybrid retrieval patterns\n\n## Key takeaways"} />,
    );

    expect(html).toMatch(/<h1[^>]*id="hybrid-retrieval-patterns"/);
    expect(html).toMatch(/<h2[^>]*id="key-takeaways"/);
  });
});

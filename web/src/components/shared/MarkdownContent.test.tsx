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
});

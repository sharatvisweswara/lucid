import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { SearchResults } from "@/components/intelligence/SearchResults";
import type { SearchResult } from "@/data/types";

const markdownResult: SearchResult = {
  document_id: "doc-1",
  title: "Markdown result",
  score: 0.91,
  best_chunk: "A **bold** snippet with `code` and [a link](https://example.com).",
  summary: "",
  source_name: "note",
  source_meta: {},
};

describe("SearchResults", () => {
  it("renders result snippets as Markdown", () => {
    const html = renderToStaticMarkup(
      <SearchResults
        query="snippet"
        results={[markdownResult]}
        selectedId={null}
        onSelect={vi.fn()}
      />,
    );

    expect(html).toContain("<strong>bold</strong>");
    expect(html).toContain("<code>code</code>");
    expect(html).toContain("a link");
    expect(html).not.toContain("**bold**");
    expect(html).not.toContain("[a link](https://example.com)");
  });
});

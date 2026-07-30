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
  content_type: "text/markdown",
  source_meta: {},
};

describe("SearchResults", () => {
  it("renders result snippets as Markdown with metadata and pagination", () => {
    const html = renderToStaticMarkup(
      <SearchResults
        query="snippet"
        results={[markdownResult]}
        totalCount={2}
        searchLatencyMs={142}
        pageSize={10}
        selectedId={null}
        onSelect={vi.fn()}
        onLoadMore={vi.fn()}
      />,
    );

    expect(html).toContain("2 Results Found");
    expect(html).toContain("Search latency: 142ms");
    expect(html).toContain("High Semantic Match");
    expect(html).toContain("Internal note");
    expect(html).toContain("Load 1 More");
    expect(html).toContain("<strong>bold</strong>");
    expect(html).toContain("<code>code</code>");
    expect(html).toContain("a link");
    expect(html).not.toContain("**bold**");
    expect(html).not.toContain("[a link](https://example.com)");
  });
});

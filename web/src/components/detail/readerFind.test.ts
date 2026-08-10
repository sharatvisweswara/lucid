// @vitest-environment jsdom

import { describe, expect, it } from "vitest";
import { clearReaderFindMatches, markReaderFindMatches } from "./readerFindMatches";

describe("reader-local find", () => {
  it("marks normalized content matches while preserving citation heading anchors", () => {
    const container = document.createElement("div");
    container.innerHTML = '<h2 id="key-takeaways">Key takeaways</h2><p>Hybrid retrieval combines keyword and semantic retrieval.</p>';

    const matches = markReaderFindMatches(container, "retrieval");

    expect(matches).toHaveLength(2);
    expect(container.querySelector("#key-takeaways")).not.toBeNull();
    expect(matches[0]?.textContent).toBe("retrieval");
    expect(matches[1]?.textContent).toBe("retrieval");
  });

  it("clears prior highlights before applying a new query", () => {
    const container = document.createElement("div");
    container.innerHTML = "<p>Local-first knowledge, local-first control.</p>";

    markReaderFindMatches(container, "local");
    const matches = markReaderFindMatches(container, "first");

    expect(matches).toHaveLength(2);
    expect(container.querySelectorAll("mark.reader-find-match")).toHaveLength(2);
    clearReaderFindMatches(container);
    expect(container.querySelectorAll("mark.reader-find-match")).toHaveLength(0);
    expect(container.textContent).toBe("Local-first knowledge, local-first control.");
  });
});

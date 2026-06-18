import { describe, expect, it } from "vitest";
import { nodeText, sectionAnchor, slugify } from "@/lib/utils";

describe("slugify", () => {
  it("lowercases and joins words with hyphens, dropping punctuation", () => {
    expect(slugify("Hybrid Retrieval Patterns!")).toBe("hybrid-retrieval-patterns");
    expect(slugify("  Key   takeaways  ")).toBe("key-takeaways");
    expect(slugify("A & C?")).toBe("a-c");
  });

  it("returns empty string for punctuation-only input", () => {
    expect(slugify("!!!")).toBe("");
  });
});

describe("sectionAnchor", () => {
  it("resolves a section path to the slug of its last segment", () => {
    expect(sectionAnchor("Ingestion > Hybrid retrieval patterns")).toBe(
      "hybrid-retrieval-patterns",
    );
    expect(sectionAnchor("Key takeaways")).toBe("key-takeaways");
  });

  it("returns null for empty or missing input", () => {
    expect(sectionAnchor(null)).toBeNull();
    expect(sectionAnchor("")).toBeNull();
    expect(sectionAnchor("   ")).toBeNull();
  });
});

describe("nodeText", () => {
  it("flattens strings, numbers, arrays, and React-like element trees", () => {
    expect(nodeText("hello")).toBe("hello");
    expect(nodeText(42)).toBe("42");
    expect(nodeText(["a", "b", 3])).toBe("ab3");
    expect(nodeText({ props: { children: "deep" } })).toBe("deep");
    expect(nodeText({ props: { children: ["x", { props: { children: "y" } }] } })).toBe("xy");
  });

  it("returns empty string for nullish or unknown input", () => {
    expect(nodeText(null)).toBe("");
    expect(nodeText(undefined)).toBe("");
    expect(nodeText({})).toBe("");
  });
});

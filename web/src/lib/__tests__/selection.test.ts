import { describe, expect, it } from "vitest";
import { selectAdjacentId } from "@/lib/selection";

describe("selectAdjacentId", () => {
  const items = [{ id: "a" }, { id: "b" }, { id: "c" }];

  it("prefers the item below the archived one", () => {
    expect(selectAdjacentId(items, "b", (item) => item.id)).toBe("c");
  });

  it("falls back to the item above when archiving the last item", () => {
    expect(selectAdjacentId(items, "c", (item) => item.id)).toBe("b");
  });

  it("returns null when the list is empty or the item is missing", () => {
    const emptyItems: { id: string }[] = [];
    expect(selectAdjacentId(emptyItems, "a", (item) => item.id)).toBeNull();
    expect(selectAdjacentId(items, "missing", (item) => item.id)).toBeNull();
  });
});

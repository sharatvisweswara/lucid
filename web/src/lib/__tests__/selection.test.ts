import { describe, expect, it } from "vitest";
import {
  reconcileSelection,
  selectAdjacentId,
  selectNextVisibleIdAfterRemoval,
  selectVisibleRange,
  toggleSelection,
} from "@/lib/selection";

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

describe("inbox multi-selection helpers", () => {
  const items = [{ id: "a" }, { id: "b" }, { id: "c" }, { id: "d" }];

  it("toggles only the requested id", () => {
    expect([...toggleSelection(new Set(["a"]), "b")]).toEqual(["a", "b"]);
    expect([...toggleSelection(new Set(["a", "b"]), "a")]).toEqual(["b"]);
  });

  it("returns an inclusive range in visible order", () => {
    expect(selectVisibleRange(items, "d", "b", (item) => item.id)).toEqual(["b", "c", "d"]);
    expect(selectVisibleRange(items, "missing", "b", (item) => item.id)).toEqual([]);
  });

  it("drops marked ids and an anchor that leave the current visible list", () => {
    expect(reconcileSelection(new Set(["a", "b"]), "b", new Set(["a", "c"]))).toEqual({
      ids: new Set(["a"]),
      anchorId: null,
    });
  });

  it("focuses the nearest surviving row after a marked range is removed", () => {
    expect(selectNextVisibleIdAfterRemoval(items, "b", new Set(["b", "c"]), (item) => item.id)).toBe("d");
    expect(selectNextVisibleIdAfterRemoval(items, "d", new Set(["c", "d"]), (item) => item.id)).toBe("b");
    expect(selectNextVisibleIdAfterRemoval(items, "a", new Set(["b"]), (item) => item.id)).toBe("a");
  });
});

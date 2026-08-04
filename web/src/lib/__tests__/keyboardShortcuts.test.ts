import { describe, expect, it } from "vitest";
import { GO_TO_ROUTES, KEYBOARD_HELP_SECTIONS, KEYBOARD_SHORTCUTS, matchesShortcut } from "@/lib/keyboardShortcuts";

describe("keyboardShortcuts", () => {
  it("documents the active shortcut groups without stale Enter guidance", () => {
    const labels = KEYBOARD_HELP_SECTIONS.flatMap((section) =>
      section.items.map((item) => item.label),
    );

    expect(labels).toContain("/ or Cmd+K or Ctrl+K");
    expect(labels).toContain("g then i / a / l / g / s");
    expect(labels).toContain("x");
    expect(KEYBOARD_SHORTCUTS.mark.description).toContain("Shift-click selects a visible range");
    expect(labels).not.toContain("Enter");
  });

  it("matches modified and plain key combos correctly", () => {
    expect(
      matchesShortcut(
        { key: "k", metaKey: true, ctrlKey: false, shiftKey: false },
        KEYBOARD_SHORTCUTS.commandPalette,
      ),
    ).toBe(true);
    expect(
      matchesShortcut(
        { key: "x", metaKey: false, ctrlKey: false, shiftKey: false },
        KEYBOARD_SHORTCUTS.mark,
      ),
    ).toBe(true);
    expect(
      matchesShortcut(
        { key: "/", metaKey: false, ctrlKey: false, shiftKey: false },
        KEYBOARD_SHORTCUTS.commandPalette,
      ),
    ).toBe(true);
    expect(
      matchesShortcut(
        { key: "/", metaKey: true, ctrlKey: false, shiftKey: false },
        KEYBOARD_SHORTCUTS.commandPalette,
      ),
    ).toBe(false);
    expect(
      matchesShortcut(
        { key: "j", metaKey: false, ctrlKey: false, shiftKey: false },
        KEYBOARD_SHORTCUTS.moveDown,
      ),
    ).toBe(true);
  });

  it("keeps the go-to destinations in one shared map", () => {
    expect(GO_TO_ROUTES).toEqual({
      i: "/",
      a: "/intelligence",
      l: "/library",
      g: "/graph",
      s: "/settings",
    });
  });
});

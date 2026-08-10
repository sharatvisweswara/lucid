// @vitest-environment jsdom

import { beforeEach, describe, expect, it } from "vitest";
import {
  SAVED_INBOX_VIEWS_STORAGE_KEY,
  buildInboxViewFilters,
  deleteInboxView,
  loadInboxViews,
  renameInboxView,
  saveInboxView,
  toInboxViewSearch,
  type SavedInboxViewFilters,
} from "./savedViews";

const filters: SavedInboxViewFilters = {
  segment: "archived",
  triage: "needs-reply",
  stream: "stream-email",
};

describe("saved Inbox views", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("round-trips the supported URL filters through versioned local storage", () => {
    const result = saveInboxView("  Follow up  ", filters);

    expect(result.ok).toBe(true);
    expect(loadInboxViews()).toEqual([
      expect.objectContaining({ name: "Follow up", filters }),
    ]);
    expect(JSON.parse(window.localStorage.getItem(SAVED_INBOX_VIEWS_STORAGE_KEY)!)).toEqual({
      version: 1,
      views: expect.any(Array),
    });
    expect(toInboxViewSearch(filters)).toEqual({
      segment: "archived",
      triage: "needs-reply",
      stream: "stream-email",
    });
  });

  it("normalizes defaults and rejects duplicate or blank names", () => {
    expect(buildInboxViewFilters({})).toEqual({ segment: "all", triage: "all" });
    expect(saveInboxView("   ", filters)).toEqual({ ok: false, error: "View name cannot be empty." });
    expect(saveInboxView("Inbox", filters).ok).toBe(true);
    expect(saveInboxView(" inbox ", filters)).toEqual({
      ok: false,
      error: 'A saved view named "inbox" already exists.',
    });
  });

  it("ignores malformed or stale stored records without breaking valid views", () => {
    window.localStorage.setItem(
      SAVED_INBOX_VIEWS_STORAGE_KEY,
      JSON.stringify({
        version: 999,
        views: [{ id: "stale", name: "Stale", filters }],
      }),
    );
    expect(loadInboxViews()).toEqual([]);

    window.localStorage.setItem(
      SAVED_INBOX_VIEWS_STORAGE_KEY,
      JSON.stringify({
        version: 1,
        views: [
          { id: "valid", name: "Valid", filters, createdAt: 1, updatedAt: 1 },
          { id: "bad", name: "", filters, createdAt: 1, updatedAt: 1 },
          { id: "bad-filter", name: "Bad filter", filters: { segment: "nope" }, createdAt: 1, updatedAt: 1 },
        ],
      }),
    );
    expect(loadInboxViews()).toEqual([
      { id: "valid", name: "Valid", filters, createdAt: 1, updatedAt: 1 },
    ]);
  });

  it("renames and deletes views while preserving duplicate-name safety", () => {
    const first = saveInboxView("First", filters);
    const second = saveInboxView("Second", { segment: "all", triage: "all" });
    if (!first.ok || !second.ok) throw new Error("expected views to save");

    expect(renameInboxView(first.view.id, " Second ")).toEqual({
      ok: false,
      error: 'A saved view named "Second" already exists.',
    });
    expect(renameInboxView(first.view.id, " Renamed ").ok).toBe(true);
    expect(deleteInboxView(second.view.id)).toBe(true);
    expect(loadInboxViews().map((view) => view.name)).toEqual(["Renamed"]);
  });
});

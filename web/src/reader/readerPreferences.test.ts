// @vitest-environment jsdom

import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  DEFAULT_READER_PREFERENCES,
  READER_PREFERENCES_STORAGE_KEY,
  READER_PREFERENCES_STORAGE_VERSION,
  parseReaderPreferences,
  persistReaderPreferences,
  readReaderPreferences,
} from "./readerPreferences";

describe("reader preferences persistence", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("defaults cleanly and round-trips a complete versioned envelope", () => {
    expect(readReaderPreferences()).toEqual(DEFAULT_READER_PREFERENCES);

    persistReaderPreferences({
      fontSize: "large",
      textWidth: "wide",
      spacing: "relaxed",
    });

    expect(JSON.parse(window.localStorage.getItem(READER_PREFERENCES_STORAGE_KEY)!)).toEqual({
      version: READER_PREFERENCES_STORAGE_VERSION,
      values: {
        fontSize: "large",
        textWidth: "wide",
        spacing: "relaxed",
      },
    });
    expect(readReaderPreferences()).toEqual({
      fontSize: "large",
      textWidth: "wide",
      spacing: "relaxed",
    });
  });

  it("sanitizes invalid v1 fields independently", () => {
    expect(
      parseReaderPreferences(
        JSON.stringify({
          version: 1,
          values: { fontSize: "large", textWidth: "endless", spacing: null },
        }),
      ),
    ).toEqual({
      fontSize: "large",
      textWidth: "standard",
      spacing: "comfortable",
    });
  });

  it.each(["not-json", JSON.stringify([]), JSON.stringify({ version: 999, values: {} })])(
    "degrades an unsupported payload to defaults: %s",
    (raw) => {
      expect(parseReaderPreferences(raw)).toEqual(DEFAULT_READER_PREFERENCES);
    },
  );

  it("keeps reads and writes usable when local storage throws", () => {
    const getItem = vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new DOMException("denied", "SecurityError");
    });
    const setItem = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("full", "QuotaExceededError");
    });

    expect(readReaderPreferences()).toEqual(DEFAULT_READER_PREFERENCES);
    expect(() =>
      persistReaderPreferences({ fontSize: "large", textWidth: "wide", spacing: "relaxed" }),
    ).not.toThrow();

    getItem.mockRestore();
    setItem.mockRestore();
  });
});

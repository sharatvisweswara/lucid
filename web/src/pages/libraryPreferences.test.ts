// @vitest-environment jsdom

import { beforeEach, describe, expect, it } from "vitest";
import {
  LIBRARY_DENSITY_STORAGE_KEY,
  readLibraryDensity,
  persistLibraryDensity,
} from "./libraryPreferences";

describe("Library density preference", () => {
  beforeEach(() => window.localStorage.clear());

  it("defaults to comfortable and restores a compact preference", () => {
    expect(readLibraryDensity()).toBe("comfortable");

    persistLibraryDensity("compact");

    expect(window.localStorage.getItem(LIBRARY_DENSITY_STORAGE_KEY)).toBe("compact");
    expect(readLibraryDensity()).toBe("compact");
  });

  it("degrades invalid stored values to comfortable", () => {
    window.localStorage.setItem(LIBRARY_DENSITY_STORAGE_KEY, "roomy");

    expect(readLibraryDensity()).toBe("comfortable");
  });
});

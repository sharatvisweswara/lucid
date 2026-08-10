export type LibraryDensity = "comfortable" | "compact";

export const LIBRARY_DENSITY_STORAGE_KEY = "hermione-library-density";

export function readLibraryDensity(): LibraryDensity {
  if (typeof window === "undefined") return "comfortable";
  return window.localStorage.getItem(LIBRARY_DENSITY_STORAGE_KEY) === "compact"
    ? "compact"
    : "comfortable";
}

export function persistLibraryDensity(density: LibraryDensity): void {
  if (typeof window !== "undefined") {
    window.localStorage.setItem(LIBRARY_DENSITY_STORAGE_KEY, density);
  }
}

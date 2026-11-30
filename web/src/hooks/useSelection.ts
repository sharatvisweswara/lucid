import { useSearch } from "@tanstack/react-router";
import { usePatchSearch } from "@/lib/navigation";

export function useSelectedId(): string | null {
  const search = useSearch({ strict: false }) as { selected?: string };
  return search.selected ?? null;
}

export function useSetSelectedId() {
  const patchSearch = usePatchSearch();
  return (id: string | null) => {
    // Selection is an in-app location: preserve it for Back/Forward traversal.
    patchSearch({ selected: id ?? undefined });
  };
}

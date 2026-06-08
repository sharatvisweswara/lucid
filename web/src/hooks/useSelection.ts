import { useSearch } from "@tanstack/react-router";
import { usePatchSearch } from "@/lib/navigation";

export function useSelectedId(): string | null {
  const search = useSearch({ strict: false }) as { selected?: string };
  return search.selected ?? null;
}

export function useSetSelectedId() {
  const patchSearch = usePatchSearch();
  return (id: string | null) => {
    patchSearch({ selected: id ?? undefined }, { replace: true });
  };
}

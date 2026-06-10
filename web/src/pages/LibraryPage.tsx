import { useNavigate, useSearch } from "@tanstack/react-router";
import { usePatchSearch } from "@/lib/navigation";
import { Icon } from "@/components/ui/icon";
import { useCallback, useMemo } from "react";
import { DocumentRow } from "@/components/shared/DocumentRow";
import { AppShell } from "@/components/shell/AppShell";
import { VirtualList } from "@/components/shared/VirtualList";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import type { DocumentStatus, LibraryFilters } from "@/data/types";
import { useLibrary } from "@/data/hooks";
import { useKeyboardNav } from "@/hooks/useKeyboardNav";
import { useSelectedId, useSetSelectedId } from "@/hooks/useSelection";

type LibrarySearch = LibraryFilters & { selected?: string };

const SOURCE_TYPES = ["", "document", "url", "note", "email", "rss", "calendar", "github", "jira"];
const STATUSES: (DocumentStatus | "")[] = ["", "pending", "processing", "ready", "failed"];

export function LibraryPage() {
  const search = useSearch({ strict: false }) as LibrarySearch;
  const navigate = useNavigate();
  const patchSearch = usePatchSearch();
  const selectedId = useSelectedId();
  const setSelected = useSetSelectedId();

  const filters: LibraryFilters = useMemo(
    () => ({
      source_type: search.source_type || undefined,
      status: (search.status as DocumentStatus) || undefined,
      entity: search.entity || undefined,
      from: search.from || undefined,
      to: search.to || undefined,
      stream_id: search.stream_id || undefined,
    }),
    [search],
  );

  const { data, isLoading, isError, error } = useLibrary(filters);
  const items = data?.items ?? [];

  const setFilter = (key: keyof LibraryFilters, value: string) => {
    patchSearch({
      [key]: value || undefined,
      selected: undefined,
    } as Record<string, string | undefined>);
  };

  const moveSelection = useCallback(
    (delta: number) => {
      if (items.length === 0) return;
      const idx = items.findIndex((d) => d.id === selectedId);
      const next = Math.max(0, Math.min(items.length - 1, (idx < 0 ? 0 : idx) + delta));
      setSelected(items[next]!.id);
    },
    [items, selectedId, setSelected],
  );

  useKeyboardNav({
    onDown: () => moveSelection(1),
    onUp: () => moveSelection(-1),
    onGoTo: (key) => {
      const routes: Record<string, string> = {
        i: "/",
        a: "/ask",
        l: "/library",
        g: "/graph",
        s: "/settings",
      };
      const to = routes[key];
      if (to) void navigate({ to });
    },
  });

  const filterSummary = [
    filters.stream_id && `stream: ${filters.stream_id}`,
    filters.source_type && `type: ${filters.source_type}`,
    filters.status && `status: ${filters.status}`,
  ]
    .filter(Boolean)
    .join(" · ");

  return (
    <AppShell
      title={filterSummary ? `Library — ${filterSummary}` : "Library"}
      detailMode="library"
      layout="standard"
    >
      <div className="flex flex-wrap items-center gap-2 border-b border-outline-variant bg-surface-container-low px-4 py-3">
        <select
          className="h-8 rounded-md border border-border bg-background px-2 text-small"
          value={filters.source_type ?? ""}
          onChange={(e) => setFilter("source_type", e.target.value)}
          aria-label="Source type filter"
        >
          {SOURCE_TYPES.map((t) => (
            <option key={t} value={t}>
              {t || "All types"}
            </option>
          ))}
        </select>
        <select
          className="h-8 rounded-md border border-border bg-background px-2 text-small"
          value={filters.status ?? ""}
          onChange={(e) => setFilter("status", e.target.value)}
          aria-label="Status filter"
        >
          {STATUSES.map((s) => (
            <option key={s} value={s}>
              {s || "All statuses"}
            </option>
          ))}
        </select>
        <Input
          className="h-8 w-32"
          placeholder="Entity id"
          defaultValue={filters.entity ?? ""}
          onBlur={(e) => setFilter("entity", e.target.value)}
        />
      </div>

      {isLoading && (
        <div className="space-y-2 p-3">
          {Array.from({ length: 8 }).map((_, i) => (
            <Skeleton key={i} className="h-16 w-full" />
          ))}
        </div>
      )}

      {isError && (
        <div className="p-4 text-status-failed text-body">
          {(error as { message?: string })?.message ?? "Failed to load library"}
        </div>
      )}

      {!isLoading && !isError && items.length === 0 && !filters.source_type && !filters.status && !filters.stream_id && (
        <div className="flex flex-1 flex-col items-center justify-center gap--2 p-8 text-center">
          <Icon name="local_library" className="text-[40px] text-muted-foreground" />
          <p className="text-body text-muted-foreground">No documents in the corpus yet</p>
        </div>
      )}

      {!isLoading && !isError && items.length === 0 && (filters.source_type || filters.status || filters.stream_id) && (
        <div className="flex flex-1 items-center justify-center p-8 text-body text-muted-foreground">
          No documents match these filters
        </div>
      )}

      {!isLoading && !isError && items.length > 0 && (
        <div className="min-h-0 flex-1 bg-surface-container-lowest">
          <VirtualList
            items={items}
            estimateSize={140}
            getKey={(doc) => doc.id}
            renderItem={(doc) => (
              <DocumentRow
                document={doc}
                selected={doc.id === selectedId}
                onClick={() => setSelected(doc.id)}
              />
            )}
          />
        </div>
      )}
    </AppShell>
  );
}

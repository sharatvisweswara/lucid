import { useNavigate, useSearch } from "@tanstack/react-router";
import { usePatchSearch } from "@/lib/navigation";
import { Icon } from "@/components/ui/icon";
import { useCallback, useEffect, useMemo, useState } from "react";
import { DocumentRow } from "@/components/shared/DocumentRow";
import { AppShell } from "@/components/shell/AppShell";
import { VirtualList } from "@/components/shared/VirtualList";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { dataClient } from "@/data";
import type { DocumentStatus, EntityResult, LibraryFilters } from "@/data/types";
import { useLibrary, useStreams } from "@/data/hooks";
import { useKeyboardNav } from "@/hooks/useKeyboardNav";
import { useSelectedId, useSetSelectedId } from "@/hooks/useSelection";

type LibrarySearch = LibraryFilters & { selected?: string; entity_name?: string };

const SOURCE_TYPES = ["", "document", "url", "note", "email", "rss", "calendar", "github", "jira"];
const STATUSES: (DocumentStatus | "")[] = ["", "pending", "processing", "ready", "failed"];
const STREAM_KINDS = ["", "rss", "email", "calendar", "github", "jira"];
const ORIGIN_FILTERS = [
  { value: "", label: "All origins" },
  { value: "stream", label: "Streams only" },
  { value: "manual", label: "Manual only" },
] as const;

function flattenEntityMatches(groups: { entities: EntityResult[] }[]): EntityResult[] {
  return groups.flatMap((group) => group.entities);
}

export function LibraryPage() {
  const search = useSearch({ strict: false }) as LibrarySearch;
  const navigate = useNavigate();
  const patchSearch = usePatchSearch();
  const selectedId = useSelectedId();
  const setSelected = useSetSelectedId();
  const { data: streams = [] } = useStreams();
  const [entityNameInput, setEntityNameInput] = useState(search.entity_name ?? "");
  const [entityLookupError, setEntityLookupError] = useState<string | null>(null);
  const [isResolvingEntity, setIsResolvingEntity] = useState(false);

  useEffect(() => {
    setEntityNameInput(search.entity_name ?? "");
  }, [search.entity_name]);

  const filters: LibraryFilters = useMemo(
    () => ({
      source_type: search.source_type || undefined,
      status: (search.status as DocumentStatus) || undefined,
      entity: search.entity || undefined,
      from: search.from || undefined,
      to: search.to || undefined,
      stream_id: search.stream_id || undefined,
      stream_kind: search.stream_kind || undefined,
      origin: search.origin || undefined,
    }),
    [search],
  );

  const { data, isLoading, isError, error } = useLibrary(filters);
  const items = data?.items ?? [];

  const setFilter = (key: keyof LibraryFilters, value: string) => {
    setEntityLookupError(null);
    patchSearch({
      [key]: value || undefined,
      selected: undefined,
    } as Record<string, string | undefined>);
  };

  const resolveEntityFilter = useCallback(
    async (rawValue: string) => {
      const value = rawValue.trim();
      setEntityLookupError(null);

      if (!value) {
        patchSearch({ entity: undefined, entity_name: undefined, selected: undefined });
        return;
      }

      setIsResolvingEntity(true);
      try {
        const groups = await dataClient.getEntities(value);
        const matches = flattenEntityMatches(groups);
        const normalized = value.toLowerCase();
        const resolved =
          matches.find((entity) => entity.name.toLowerCase() === normalized) ??
          matches.find((entity) => entity.name.toLowerCase().startsWith(normalized)) ??
          matches[0];

        if (!resolved) {
          patchSearch({ entity: undefined, entity_name: value, selected: undefined });
          setEntityLookupError(`No entity found for "${value}"`);
          return;
        }

        setEntityNameInput(resolved.name);
        patchSearch({
          entity: String(resolved.entity_id),
          entity_name: resolved.name,
          selected: undefined,
        });
      } catch {
        setEntityLookupError("Failed to resolve entity name");
      } finally {
        setIsResolvingEntity(false);
      }
    },
    [patchSearch],
  );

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
        a: "/intelligence",
        l: "/library",
        g: "/graph",
        s: "/settings",
      };
      const to = routes[key];
      if (to) void navigate({ to });
    },
  });

  const filterSummary = [
    filters.origin && `origin: ${filters.origin}`,
    filters.stream_kind && `kind: ${filters.stream_kind}`,
    filters.stream_id &&
      `stream: ${streams.find((stream) => stream.id === filters.stream_id)?.title ?? filters.stream_id}`,
    filters.source_type && `type: ${filters.source_type}`,
    filters.status && `status: ${filters.status}`,
    search.entity_name && `entity: ${search.entity_name}`,
  ]
    .filter(Boolean)
    .join(" · ");

  return (
    <AppShell
      title={filterSummary ? `Library — ${filterSummary}` : "Library"}
      detailMode="library"
    >
      <div className="flex flex-wrap items-center gap-2 border-b border-outline-variant bg-surface-container-low px-4 py-3">
        <select
          className="h-8 rounded-md border border-border bg-background px-2 text-small"
          value={filters.origin ?? ""}
          onChange={(e) => setFilter("origin", e.target.value)}
          aria-label="Document origin filter"
        >
          {ORIGIN_FILTERS.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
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
          value={filters.stream_kind ?? ""}
          onChange={(e) => setFilter("stream_kind", e.target.value)}
          aria-label="Stream kind filter"
        >
          {STREAM_KINDS.map((kind) => (
            <option key={kind} value={kind}>
              {kind ? `${kind} streams` : "All stream kinds"}
            </option>
          ))}
        </select>
        <select
          className="h-8 min-w-48 rounded-md border border-border bg-background px-2 text-small"
          value={filters.stream_id ?? ""}
          onChange={(e) => setFilter("stream_id", e.target.value)}
          aria-label="Specific stream filter"
        >
          <option value="">All streams</option>
          {streams.map((stream) => (
            <option key={stream.id} value={stream.id}>
              {stream.title ?? stream.url}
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
          className="h-8 w-48"
          placeholder="Entity name"
          value={entityNameInput}
          onChange={(e) => {
            setEntityNameInput(e.target.value);
            setEntityLookupError(null);
          }}
          onBlur={(e) => void resolveEntityFilter(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              void resolveEntityFilter(entityNameInput);
            }
          }}
        />
        {isResolvingEntity && (
          <span className="font-label text-micro uppercase tracking-wide text-outline">
            Resolving entity…
          </span>
        )}
        {entityLookupError && (
          <span className="font-label text-micro text-status-failed">{entityLookupError}</span>
        )}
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

      {!isLoading &&
        !isError &&
        items.length === 0 &&
        !filters.source_type &&
        !filters.status &&
        !filters.stream_id &&
        !filters.stream_kind &&
        !filters.origin &&
        !filters.entity && (
        <div className="flex flex-1 flex-col items-center justify-center gap--2 p-8 text-center">
          <Icon name="local_library" className="text-[40px] text-muted-foreground" />
          <p className="text-body text-muted-foreground">No documents in the corpus yet</p>
        </div>
        )}

      {!isLoading &&
        !isError &&
        items.length === 0 &&
        (filters.source_type ||
          filters.status ||
          filters.stream_id ||
          filters.stream_kind ||
          filters.origin ||
          filters.entity) && (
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

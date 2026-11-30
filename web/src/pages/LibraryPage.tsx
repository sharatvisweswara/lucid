import { useNavigate, useSearch } from "@tanstack/react-router";
import { usePatchSearch } from "@/lib/navigation";
import { Icon } from "@/components/ui/icon";
import { useCallback, useMemo, useState } from "react";
import { categoryLabel } from "@/lib/understandingLabels";
import { DocumentRow } from "@/components/shared/DocumentRow";
import { AppShell } from "@/components/shell/AppShell";
import { VirtualList } from "@/components/shared/VirtualList";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { dataClient } from "@/data";
import type {
  DocumentStatus,
  EntityResult,
  LibraryFilters,
  LibraryOrder,
  LibrarySort,
} from "@/data/types";
import { useLibrary, useReprocessDocument, useStreams } from "@/data/hooks";
import { useKeyboardNav } from "@/hooks/useKeyboardNav";
import { useSelectedId, useSetSelectedId } from "@/hooks/useSelection";
import {
  persistLibraryDensity,
  readLibraryDensity,
  type LibraryDensity,
} from "./libraryPreferences";

type LibrarySearch = LibraryFilters & { selected?: string; entity_name?: string; cursor?: string };

const SOURCE_TYPES = ["document", "url", "note", "email", "rss", "calendar", "github", "jira", "privacy", "plaid", "teller"];
const STATUSES: DocumentStatus[] = ["pending", "processing", "ready", "failed"];
const STREAM_KINDS = ["rss", "email", "calendar", "github", "jira", "slack", "privacy", "plaid", "teller"];
const ORIGIN_FILTERS = [
  { value: "all", label: "All" },
  { value: "stream", label: "Streams" },
  { value: "manual", label: "Manual" },
] as const;
const SORT_OPTIONS: { value: LibrarySort; label: string }[] = [
  { value: "created_at", label: "Created" },
  { value: "updated_at", label: "Updated" },
  { value: "source", label: "Source" },
];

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
  const reprocess = useReprocessDocument();
  const [entityNameInput, setEntityNameInput] = useState(search.entity_name ?? "");
  const [prevEntityName, setPrevEntityName] = useState(search.entity_name);

  if (search.entity_name !== prevEntityName) {
    setEntityNameInput(search.entity_name ?? "");
    setPrevEntityName(search.entity_name);
  }

  const [entityLookupError, setEntityLookupError] = useState<string | null>(null);
  const [isResolvingEntity, setIsResolvingEntity] = useState(false);
  const [density, setDensity] = useState<LibraryDensity>(readLibraryDensity);
  const sort: LibrarySort =
    search.sort === "updated_at" || search.sort === "source" ? search.sort : "created_at";
  const order: LibraryOrder = search.order === "asc" ? "asc" : "desc";

  const filters: LibraryFilters = useMemo(
    () => ({
      source_type: search.source_type || undefined,
      category: search.category || undefined,
      status: (search.status as DocumentStatus) || undefined,
      entity: search.entity || undefined,
      from: search.from || undefined,
      to: search.to || undefined,
      stream_id: search.stream_id || undefined,
      stream_kind: search.stream_kind || undefined,
      origin: search.origin || undefined,
      sort,
      order,
    }),
    [search, sort, order],
  );

  const hasActiveFilters = Boolean(
    filters.category || filters.source_type ||
      filters.status ||
      filters.stream_id ||
      filters.stream_kind ||
      filters.origin ||
      filters.entity ||
      filters.from ||
      filters.to,
  );

  const { data, isLoading, isError, error } = useLibrary(filters, undefined, search.cursor);
  const items = useMemo(() => data?.items ?? [], [data?.items]);

  const setFilter = (key: keyof LibraryFilters, value: string) => {
    setEntityLookupError(null);
    patchSearch({
      [key]: value === "all" ? undefined : value || undefined,
      selected: undefined,
      cursor: undefined,
    } as Record<string, string | undefined>);
  };

  const clearFilters = () => {
    setEntityNameInput("");
    setEntityLookupError(null);
    patchSearch({
      source_type: undefined,
      category: undefined,
      status: undefined,
      entity: undefined,
      from: undefined,
      to: undefined,
      stream_id: undefined,
      stream_kind: undefined,
      origin: undefined,
      entity_name: undefined,
      selected: undefined,
      cursor: undefined,
    });
  };

  const resolveEntityFilter = useCallback(
    async (rawValue: string) => {
      const value = rawValue.trim();
      setEntityLookupError(null);

      if (!value) {
        patchSearch({ entity: undefined, entity_name: undefined, selected: undefined, cursor: undefined });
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
          patchSearch({ entity: undefined, entity_name: value, selected: undefined, cursor: undefined });
          setEntityLookupError(`No entity found for "${value}"`);
          return;
        }

        setEntityNameInput(resolved.name);
        patchSearch({
          entity: String(resolved.entity_id),
          entity_name: resolved.name,
          selected: undefined,
          cursor: undefined,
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
    filters.category && categoryLabel(filters.category),
    filters.origin && `origin: ${filters.origin}`,
    filters.stream_kind && `kind: ${filters.stream_kind}`,
    filters.stream_id &&
      `stream: ${streams.find((stream) => stream.id === filters.stream_id)?.title ?? filters.stream_id}`,
    filters.source_type && `type: ${filters.source_type}`,
    filters.status && `status: ${filters.status}`,
    search.entity_name && `entity: ${search.entity_name}`,
    filters.from && `from: ${filters.from}`,
    filters.to && `to: ${filters.to}`,
  ]
    .filter(Boolean)
    .join(" · ");

  const setSort = (nextSort: LibrarySort) => {
    patchSearch({ sort: nextSort, selected: undefined, cursor: undefined });
  };

  const setOrder = (nextOrder: LibraryOrder) => {
    patchSearch({ order: nextOrder, selected: undefined, cursor: undefined });
  };

  const setLibraryDensity = (nextDensity: LibraryDensity) => {
    setDensity(nextDensity);
    persistLibraryDensity(nextDensity);
  };

  return (
    <AppShell
      title={filterSummary ? `Library — ${filterSummary}` : "Library"}
      detailMode="library"
    >
      <div className="flex flex-wrap items-center gap-4 bg-surface-container-low px-4 py-2">
        <Tabs
          value={filters.origin ?? "all"}
          onValueChange={(val) => setFilter("origin", val)}
        >
          <TabsList>
            {ORIGIN_FILTERS.map((opt) => (
              <TabsTrigger key={opt.value} value={opt.value}>
                {opt.label}
              </TabsTrigger>
            ))}
          </TabsList>
        </Tabs>

        <div className="flex items-center gap-2">
          <Select value={filters.category ?? "all"} onValueChange={value => setFilter("category", value)}>
            <SelectTrigger className="w-[160px]"><SelectValue placeholder="All categories" /></SelectTrigger>
            <SelectContent><SelectItem value="all">All categories</SelectItem>
              {["finance", "travel", "commerce.order", "travel.reservation"].map(value => <SelectItem key={value} value={value}>{categoryLabel(value)}</SelectItem>)}
            </SelectContent>
          </Select>
          <Select
            value={filters.source_type ?? "all"}
            onValueChange={(val) => setFilter("source_type", val)}
          >
            <SelectTrigger className="w-[120px]">
              <SelectValue placeholder="All types" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All types</SelectItem>
              {SOURCE_TYPES.map((t) => (
                <SelectItem key={t} value={t}>
                  {t === "teller" ? "Teller (archived)" : t}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>

          <Select
            value={filters.stream_kind ?? "all"}
            onValueChange={(val) => setFilter("stream_kind", val)}
          >
            <SelectTrigger className="w-[140px]">
              <SelectValue placeholder="All kinds" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All kinds</SelectItem>
              {STREAM_KINDS.map((kind) => (
                <SelectItem key={kind} value={kind}>
                  {kind === "teller" ? "Teller (archived)" : kind} streams
                </SelectItem>
              ))}
            </SelectContent>
          </Select>

          <Select
            value={filters.stream_id ?? "all"}
            onValueChange={(val) => setFilter("stream_id", val)}
          >
            <SelectTrigger className="w-[180px]">
              <SelectValue placeholder="All streams" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All streams</SelectItem>
              {streams.map((stream) => (
                <SelectItem key={stream.id} value={stream.id}>
                  {stream.title ?? stream.url}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>

          <Select
            value={filters.status ?? "all"}
            onValueChange={(val) => setFilter("status", val)}
          >
            <SelectTrigger className="w-[120px]">
              <SelectValue placeholder="All statuses" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All statuses</SelectItem>
              {STATUSES.map((s) => (
                <SelectItem key={s} value={s}>
                  {s}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>

          <Select value={sort} onValueChange={(value) => setSort(value as LibrarySort)}>
            <SelectTrigger className="w-[130px]" aria-label="Sort library documents">
              <SelectValue placeholder="Sort by" />
            </SelectTrigger>
            <SelectContent>
              {SORT_OPTIONS.map((option) => (
                <SelectItem key={option.value} value={option.value}>
                  {option.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>

          <Select value={order} onValueChange={(value) => setOrder(value as LibraryOrder)}>
            <SelectTrigger className="w-[115px]" aria-label="Sort direction">
              <SelectValue placeholder="Order" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="desc">Descending</SelectItem>
              <SelectItem value="asc">Ascending</SelectItem>
            </SelectContent>
          </Select>
        </div>

        <div className="flex items-center gap-2">
          <span className="font-label text-micro text-outline">Compact</span>
          <Switch
            aria-label="Use compact library rows"
            checked={density === "compact"}
            onCheckedChange={(compact) => setLibraryDensity(compact ? "compact" : "comfortable")}
          />
        </div>

        <div className="relative flex-1 min-w-[200px]">
          <Input
            className="h-8 rounded-md bg-surface-container-highest pr-8"
            placeholder="Filter by entity..."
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
            <div className="absolute right-2 top-1/2 -translate-y-1/2">
              <Icon name="progress_activity" className="animate-spin text-small text-outline" />
            </div>
          )}
        </div>

        {hasActiveFilters && (
          <Button
            variant="ghost"
            size="sm"
            onClick={clearFilters}
            className="h-8 text-primary hover:bg-primary/5"
          >
            Clear
          </Button>
        )}

        {hasActiveFilters && (
          <Button
            variant="outline"
            size="sm"
            onClick={() =>
              void navigate({
                to: "/intelligence",
                search: { ...filters, entity_name: search.entity_name, mode: "ask" },
              })
            }
          >
            <Icon name="auto_awesome" className="text-base" />
            Ask this scope
          </Button>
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
        !hasActiveFilters && (
        <div className="flex flex-1 flex-col items-center justify-center gap--2 p-8 text-center">
          <Icon name="local_library" className="text-[40px] text-muted-foreground" />
          <p className="text-body text-muted-foreground">No documents in the corpus yet</p>
        </div>
        )}

      {!isLoading &&
        !isError &&
        items.length === 0 &&
        hasActiveFilters && (
        <div className="flex flex-1 items-center justify-center p-8 text-body text-muted-foreground">
          No documents match these filters
        </div>
        )}

      {!isLoading && !isError && items.length > 0 && (
        <div className="min-h-0 flex-1 bg-surface-container-lowest">
          <VirtualList
            items={items}
            estimateSize={density === "compact" ? 88 : 140}
            getKey={(doc) => doc.id}
            renderItem={(doc) => (
              <DocumentRow
                document={doc}
                compact={density === "compact"}
                selected={doc.id === selectedId}
                onClick={() => setSelected(doc.id)}
                action={
                  doc.status === "failed" && doc.error_message !== "superseded_source_capture" ? (
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={reprocess.isPending}
                      onClick={(e) => {
                        e.stopPropagation();
                        reprocess.mutate(doc.id);
                      }}
                    >
                      {reprocess.isPending ? "Queuing…" : "Reprocess"}
                    </Button>
                  ) : undefined
                }
              />
            )}
          />
        </div>
      )}
    </AppShell>
  );
}

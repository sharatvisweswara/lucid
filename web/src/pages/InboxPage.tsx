import { useNavigate, useSearch } from "@tanstack/react-router";
import { usePatchSearch } from "@/lib/navigation";
import { Inbox, Plus } from "lucide-react";
import { useCallback, useMemo } from "react";
import { Link } from "@tanstack/react-router";
import { InboxRow } from "@/components/inbox/InboxRow";
import { AppShell } from "@/components/shell/AppShell";
import { VirtualList } from "@/components/shared/VirtualList";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  useArchiveInboxItem,
  useInbox,
  useStreams,
  useUnarchiveInboxItem,
} from "@/data/hooks";
import { useKeyboardNav } from "@/hooks/useKeyboardNav";
import { useSelectedId, useSetSelectedId } from "@/hooks/useSelection";

type InboxSearch = {
  selected?: string;
  segment?: string;
  stream?: string;
  grouped?: string;
};

export function InboxPage() {
  const search = useSearch({ strict: false }) as InboxSearch;
  const navigate = useNavigate();
  const patchSearch = usePatchSearch();
  const rawSegment = search.segment ?? "all";
  const stateSegment: "all" | "archived" = rawSegment === "archived" ? "archived" : "all";
  const legacyStreamId = rawSegment.startsWith("stream:") ? rawSegment.slice("stream:".length) : undefined;
  const selectedId = useSelectedId();
  const setSelected = useSetSelectedId();
  const { data, isLoading, isError, error } = useInbox(stateSegment);
  const { data: streams = [] } = useStreams();
  const archive = useArchiveInboxItem();
  const unarchive = useUnarchiveInboxItem();

  const items = data?.items ?? [];
  const inboxStreams = useMemo(
    () => streams.filter((stream) => stream.enabled && stream.mode === "inbox"),
    [streams],
  );
  const selectedStreamId = useMemo(() => {
    const raw = search.stream ?? legacyStreamId;
    if (!raw) return undefined;
    return inboxStreams.some((stream) => stream.id === raw) ? raw : undefined;
  }, [search.stream, legacyStreamId, inboxStreams]);
  const visibleItems = useMemo(() => {
    if (!selectedStreamId) return items;
    return items.filter((item) => item.document.stream_id === selectedStreamId);
  }, [items, selectedStreamId]);
  const isArchived = stateSegment === "archived";

  const title = useMemo(() => {
    if (stateSegment === "archived") return "Archived";
    return "Inbox";
  }, [stateSegment]);

  const setStateSegment = (value: string) => {
    if (value !== "all" && value !== "archived") return;
    patchSearch({ segment: value, selected: undefined });
  };

  const toggleStream = (streamId: string) => {
    patchSearch({
      segment: stateSegment,
      stream: selectedStreamId === streamId ? undefined : streamId,
      selected: undefined,
    });
  };

  const moveSelection = useCallback(
    (delta: number) => {
      if (visibleItems.length === 0) return;
      const idx = visibleItems.findIndex((i) => i.document.id === selectedId);
      const next = Math.max(0, Math.min(visibleItems.length - 1, idx + delta));
      setSelected(visibleItems[next]!.document.id);
    },
    [visibleItems, selectedId, setSelected],
  );

  useKeyboardNav({
    onDown: () => moveSelection(1),
    onUp: () => moveSelection(-1),
    onArchive: () => {
      if (selectedId && !isArchived) archive.mutate(selectedId);
      if (selectedId && isArchived) unarchive.mutate(selectedId);
    },
    onGoTo: (key) => {
      const routes: Record<string, string> = {
        i: "/",
        a: "/ask",
        l: "/library",
        g: "/entities",
        s: "/settings",
      };
      const to = routes[key];
      if (to) void navigate({ to });
    },
  });

  return (
    <AppShell title={title} detailMode="inbox">
      <div className="sticky top-0 z-10 flex flex-col gap-2 border-b border-outline-variant bg-surface/80 px-4 py-3 backdrop-blur-md">
        <Tabs value={stateSegment} onValueChange={setStateSegment}>
          <TabsList className="h-auto flex-wrap">
            <TabsTrigger value="all">Active</TabsTrigger>
            <TabsTrigger value="archived">Archived</TabsTrigger>
          </TabsList>
        </Tabs>

        <div className="flex flex-wrap items-center gap-2">
          {inboxStreams.map((stream) => {
            const isActive = selectedStreamId === stream.id;
            const label = stream.title ?? stream.kind.toUpperCase();

            return (
              <Button
                key={stream.id}
                type="button"
                variant={isActive ? "secondary" : "outline"}
                size="sm"
                className="rounded-full"
                onClick={() => toggleStream(stream.id)}
                aria-pressed={isActive}
              >
                {label}
              </Button>
            );
          })}

          <div className="ml-auto" aria-hidden>
            {/* Placeholder for future filter controls (date range, entities, etc.). */}
          </div>
        </div>
      </div>

      {isLoading && (
        <div className="space-y-2 p-3">
          {Array.from({ length: 6 }).map((_, i) => (
            <Skeleton key={i} className="h-16 w-full" />
          ))}
        </div>
      )}

      {isError && (
        <div className="p-4 text-status-failed text-body">
          {(error as { message?: string })?.message ?? "Failed to load inbox"}
        </div>
      )}

      {!isLoading && !isError && visibleItems.length === 0 && streams.length === 0 && (
        <div className="flex flex-1 flex-col items-center justify-center gap-3 p-8 text-center">
          <Inbox className="h-10 w-10 text-muted-foreground" />
          <p className="text-body text-muted-foreground">No streams configured yet</p>
          <Button asChild size="sm">
            <Link to="/settings">
              <Plus className="h-4 w-4" />
              Add a source
            </Link>
          </Button>
        </div>
      )}

      {!isLoading && !isError && visibleItems.length === 0 && streams.length > 0 && (
        <div className="flex flex-1 flex-col items-center justify-center gap-2 p-8 text-center">
          <p className="text-heading font-semibold">
            {isArchived ? "No archived items" : "Inbox zero"}
          </p>
          <p className="text-body text-muted-foreground">
            {isArchived ? "Nothing has been archived yet." : "All caught up — nothing active in this view."}
          </p>
        </div>
      )}

      {!isLoading && !isError && visibleItems.length > 0 && (
        <div className="min-h-0 flex-1 bg-surface-container-lowest">
          <VirtualList
            items={visibleItems}
            estimateSize={140}
            getKey={(item) => item.document.id}
            renderItem={(item) => (
              <InboxRow
                item={item}
                selected={item.document.id === selectedId}
                onClick={() => setSelected(item.document.id)}
              />
            )}
          />
        </div>
      )}
    </AppShell>
  );
}

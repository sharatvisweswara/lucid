import { useNavigate, useSearch } from "@tanstack/react-router";
import { usePatchSearch } from "@/lib/navigation";
import { Icon } from "@/components/ui/icon";
import { useCallback, useMemo } from "react";
import { Link } from "@tanstack/react-router";
import { InboxRow } from "@/components/inbox/InboxRow";
import { AppShell } from "@/components/shell/AppShell";
import { VirtualList } from "@/components/shared/VirtualList";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import {
  useArchiveInboxItem,
  useInbox,
  useStreams,
  useUnarchiveInboxItem,
} from "@/data/hooks";
import { useKeyboardNav } from "@/hooks/useKeyboardNav";
import { useSelectedId, useSetSelectedId } from "@/hooks/useSelection";
import { cn } from "@/lib/utils";

const TRIAGE_TABS = [
  { value: "all", label: "All" },
  { value: "urgent", label: "Urgent" },
  { value: "needs-reply", label: "Needs Reply" },
  { value: "informational", label: "Informational" },
  { value: "promotional", label: "Promotional" },
] as const;

type TriageTab = (typeof TRIAGE_TABS)[number]["value"];

type InboxSearch = {
  selected?: string;
  segment?: string;
  stream?: string;
  triage?: string;
};

export function InboxPage() {
  const search = useSearch({ strict: false }) as InboxSearch;
  const navigate = useNavigate();
  const patchSearch = usePatchSearch();
  const rawSegment = search.segment ?? "all";
  const stateSegment: "all" | "archived" = rawSegment === "archived" ? "archived" : "all";
  const activeTriageTab: TriageTab =
    (TRIAGE_TABS.find((t) => t.value === search.triage)?.value as TriageTab | undefined) ?? "all";
  const triageLabel = activeTriageTab === "all" ? undefined : activeTriageTab;
  const selectedId = useSelectedId();
  const setSelected = useSetSelectedId();
  const { data, isLoading, isError, error } = useInbox(stateSegment, triageLabel);
  const { data: streams = [] } = useStreams();
  const archive = useArchiveInboxItem();
  const unarchive = useUnarchiveInboxItem();

  const items = data?.items ?? [];
  const inboxStreams = useMemo(
    () => streams.filter((stream) => stream.enabled && stream.mode === "inbox"),
    [streams],
  );
  const selectedStreamId = useMemo(() => {
    const raw = search.stream;
    if (!raw) return undefined;
    return inboxStreams.some((stream) => stream.id === raw) ? raw : undefined;
  }, [search.stream, inboxStreams]);
  const visibleItems = useMemo(() => {
    if (!selectedStreamId) return items;
    return items.filter((item) => item.document.stream_id === selectedStreamId);
  }, [items, selectedStreamId]);
  const isArchived = stateSegment === "archived";

  const title = useMemo(() => {
    if (stateSegment === "archived") return "Archive";
    return "Inbox";
  }, [stateSegment]);

  const toggleTriageTab = (value: TriageTab) => {
    patchSearch({ triage: value === "all" ? undefined : value, selected: undefined });
  };

  const toggleStateFilter = (value: "all" | "streams") => {
    patchSearch({ selected: undefined, stream: value === "all" ? undefined : selectedStreamId });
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
        g: "/graph",
        s: "/settings",
      };
      const to = routes[key];
      if (to) void navigate({ to });
    },
  });

  const streamMode = selectedStreamId ? "streams" : "all";

  return (
    <AppShell title={title} detailMode="inbox" layout="inbox">
      <div className="sticky top-0 z-10 border-b border-outline-variant bg-surface/80 backdrop-blur-md">
        <div className="flex items-center gap-1 overflow-x-auto px-4 py-2">
          {TRIAGE_TABS.map((tab) => (
            <button
              key={tab.value}
              type="button"
              className={cn(
                "shrink-0 rounded-md px-3 py-1 font-label text-caption font-bold transition-colors",
                activeTriageTab === tab.value
                  ? "bg-surface-container-lowest text-primary shadow-sm"
                  : "text-on-surface-variant hover:bg-surface-container-high",
              )}
              onClick={() => toggleTriageTab(tab.value)}
            >
              {tab.label}
            </button>
          ))}
          <div className="ml-auto shrink-0">
            <div className="inline-flex items-center gap-1 rounded-lg bg-surface-container p-1">
              <button
                type="button"
                className={cn(
                  "rounded-md px-3 py-1 font-label text-caption font-bold transition-colors",
                  streamMode === "all"
                    ? "bg-surface-container-lowest text-primary shadow-sm"
                    : "text-on-surface-variant hover:bg-surface-container-high",
                )}
                onClick={() => toggleStateFilter("all")}
              >
                All
              </button>
              <button
                type="button"
                className={cn(
                  "rounded-md px-3 py-1 font-label text-caption font-bold transition-colors",
                  streamMode === "streams"
                    ? "bg-surface-container-lowest text-primary shadow-sm"
                    : "text-on-surface-variant hover:bg-surface-container-high",
                )}
                onClick={() => toggleStateFilter("streams")}
              >
                Streams
              </button>
            </div>
          </div>
        </div>
      </div>

      {streamMode === "streams" && inboxStreams.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 border-b border-outline-variant bg-surface-container-low px-4 py-2">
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
        </div>
      )}

      {isLoading && (
        <div className="space-y-2 p-3">
          {Array.from({ length: 6 }).map((_, i) => (
            <Skeleton key={i} className="h-16 w-full" />
          ))}
        </div>
      )}

      {isError && (
        <div className="p-4 text-body text-status-failed">
          {(error as { message?: string })?.message ?? "Failed to load inbox"}
        </div>
      )}

      {!isLoading && !isError && visibleItems.length === 0 && streams.length === 0 && (
        <div className="flex flex-1 flex-col items-center justify-center gap-3 p-8 text-center">
          <Icon name="inbox" className="text-[40px] text-muted-foreground" />
          <p className="text-body text-muted-foreground">No streams configured yet</p>
          <Button asChild size="sm">
            <Link to="/settings">
              <Icon name="add" className="text-base" />
              Add a source
            </Link>
          </Button>
        </div>
      )}

      {!isLoading && !isError && visibleItems.length === 0 && streams.length > 0 && (
        <div className="flex flex-1 flex-col items-center justify-center gap-2 p-8 text-center">
          <p className="text-heading font-semibold">{isArchived ? "No archived items" : "Inbox zero"}</p>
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

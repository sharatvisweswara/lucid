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
import type { InboxSegment } from "@/data/types";
import {
  useAdmitInboxItem,
  useArchiveInboxItem,
  useInbox,
  useRejectInboxItem,
  useStreams,
  useUnarchiveInboxItem,
} from "@/data/hooks";
import { useKeyboardNav } from "@/hooks/useKeyboardNav";
import { useSelectedId, useSetSelectedId } from "@/hooks/useSelection";

type InboxSearch = {
  selected?: string;
  segment?: string;
  grouped?: string;
};

export function InboxPage() {
  const search = useSearch({ strict: false }) as InboxSearch;
  const navigate = useNavigate();
  const patchSearch = usePatchSearch();
  const segment = (search.segment ?? "all") as InboxSegment;
  const selectedId = useSelectedId();
  const setSelected = useSetSelectedId();
  const { data, isLoading, isError, error } = useInbox(segment);
  const { data: streams = [] } = useStreams();
  const archive = useArchiveInboxItem();
  const unarchive = useUnarchiveInboxItem();
  const admit = useAdmitInboxItem();
  const reject = useRejectInboxItem();

  const items = data?.items ?? [];
  const isQuarantine = segment === "quarantine";
  const isArchived = segment === "archived";

  const title = useMemo(() => {
    if (segment === "quarantine") return "Quarantine review";
    if (segment === "archived") return "Archived";
    if (segment.startsWith("stream:")) {
      const id = segment.slice("stream:".length);
      const stream = streams.find((s) => s.id === id);
      return stream?.title ?? "Stream";
    }
    return "Inbox";
  }, [segment, streams]);

  const setSegment = (value: string) => {
    patchSearch({ segment: value, selected: undefined });
  };

  const moveSelection = useCallback(
    (delta: number) => {
      if (items.length === 0) return;
      const idx = items.findIndex((i) => i.document.id === selectedId);
      const next = Math.max(0, Math.min(items.length - 1, idx + delta));
      setSelected(items[next]!.document.id);
    },
    [items, selectedId, setSelected],
  );

  useKeyboardNav({
    onDown: () => moveSelection(1),
    onUp: () => moveSelection(-1),
    onArchive: () => {
      if (selectedId && !isQuarantine && !isArchived) archive.mutate(selectedId);
      if (selectedId && isArchived) unarchive.mutate(selectedId);
    },
    onAdmit: () => {
      if (selectedId && isQuarantine) admit.mutate(selectedId);
    },
    onReject: () => {
      if (selectedId && isQuarantine) reject.mutate({ id: selectedId, reason: "spam" });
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
    <AppShell title={title} detailMode="inbox" isQuarantine={isQuarantine}>
      <div className="sticky top-0 z-10 flex items-center gap-2 border-b border-outline-variant bg-surface/80 px-4 py-3 backdrop-blur-md">
        <Tabs value={segment} onValueChange={setSegment}>
          <TabsList className="h-auto flex-wrap">
            <TabsTrigger value="all">Active</TabsTrigger>
            <TabsTrigger value="archived">Archived</TabsTrigger>
            {streams
              .filter((s) => s.enabled && s.mode === "inbox")
              .map((s) => (
                <TabsTrigger key={s.id} value={`stream:${s.id}`}>
                  {s.title ?? s.kind}
                </TabsTrigger>
              ))}
            <TabsTrigger value="quarantine">Quarantine</TabsTrigger>
          </TabsList>
        </Tabs>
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

      {!isLoading && !isError && items.length === 0 && streams.length === 0 && (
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

      {!isLoading && !isError && items.length === 0 && streams.length > 0 && (
        <div className="flex flex-1 flex-col items-center justify-center gap-2 p-8 text-center">
          <p className="text-heading font-semibold">
            {isArchived ? "No archived items" : "Inbox zero"}
          </p>
          <p className="text-body text-muted-foreground">
            {isArchived
              ? "Nothing has been archived yet."
              : "All caught up — nothing active in this view."}
          </p>
        </div>
      )}

      {!isLoading && !isError && items.length > 0 && (
        <div className="min-h-0 flex-1 bg-surface-container-lowest">
          <VirtualList
            items={items}
            estimateSize={140}
            getKey={(item) => item.document.id}
            renderItem={(item) => (
              <InboxRow
                item={item}
                selected={item.document.id === selectedId}
                onClick={() => setSelected(item.document.id)}
                showClassifier={isQuarantine}
              />
            )}
          />
        </div>
      )}
    </AppShell>
  );
}

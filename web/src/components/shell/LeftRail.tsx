import { Link, useNavigate, useRouterState, useSearch } from "@tanstack/react-router";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { SourceIcon } from "@/components/shared/SourceIcon";
import {
  useCapabilities,
  useInbox,
  useRecentIntelligence,
  useRedoSession,
  useStreamChatMessage,
  useStreams,
} from "@/data/hooks";
import type { IntelligenceMode, RecentIntelligenceItem } from "@/data/types";
import { cn, formatRelativeTime } from "@/lib/utils";
import { RecentIntelligenceActions } from "./RecentIntelligenceActions";
import { buildChatContinuationMessage } from "./recentIntelligenceActionContext";
import { SavedInboxViews } from "@/components/inbox/SavedInboxViews";
import {
  buildInboxViewFilters,
  toInboxViewSearch,
  useSavedInboxViews,
} from "@/components/inbox/savedViews";

const BASE_NAV = [
  { to: "/", label: "Inbox", icon: "inbox" },
  { to: "/intelligence", label: "Intelligence", icon: "auto_awesome" },
  { to: "/library", label: "Library", icon: "local_library" },
  { to: "/graph", label: "Graph", icon: "hub" },
  { to: "/activity", label: "Activity", icon: "monitoring" },
  { to: "/settings", label: "Settings", icon: "settings" },
] as const;

const RECENT_MODE_ICON: Record<IntelligenceMode, string> = {
  ask: "chat_bubble",
  search: "search",
  chat: "forum",
};

interface LeftRailProps {
  collapsed: boolean;
  onToggleCollapse: () => void;
  onOpenCommand: () => void;
  width?: number;
  resizing?: boolean;
}

export function LeftRail({
  collapsed,
  onToggleCollapse,
  onOpenCommand,
  width,
  resizing,
}: LeftRailProps) {
  const navigate = useNavigate();
  const pathname = useRouterState({ select: (s) => s.location.pathname });
  const search = useSearch({ strict: false }) as Record<string, string | undefined>;
  const { data: streams = [] } = useStreams();
  const { data: capabilities } = useCapabilities({ staleTime: Infinity });
  const { data: inbox } = useInbox("all");
  const { data: recents = [] } = useRecentIntelligence();
  const savedInboxViews = useSavedInboxViews();
  const redoSession = useRedoSession();
  const streamChatMessage = useStreamChatMessage();
  const [continuingId, setContinuingId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<{ id: string; message: string } | null>(null);
  const activeStreams = streams.filter((s) => s.enabled && s.mode === "inbox");
  const activeInboxFilters = buildInboxViewFilters(search);
  const availableStreamIds = new Set(activeStreams.map((stream) => stream.id));

  const restoreSavedView = (filters: Parameters<typeof toInboxViewSearch>[0]) => {
    void navigate({ to: "/", search: toInboxViewSearch(filters) as never });
  };

  const askAgain = (item: RecentIntelligenceItem) => {
    if (redoSession.isPending || streamChatMessage.isPending) return;
    setActionError(null);
    redoSession.mutate(item.id, {
      onSuccess: (session) => {
        void navigate({ to: "/intelligence", search: { mode: session.mode, session: session.id } });
      },
      onError: () => setActionError({ id: item.id, message: "Couldn't ask again. Try again." }),
    });
  };

  const continueAsChat = (item: RecentIntelligenceItem) => {
    if (redoSession.isPending || streamChatMessage.isPending) return;
    setActionError(null);
    setContinuingId(item.id);
    streamChatMessage.mutate(
      {
        conversationId: null,
        message: buildChatContinuationMessage(item),
        onEvent: (event) => {
          if (event.event === "message_started") {
            void navigate({
              to: "/intelligence",
              search: { mode: "chat", session: event.data.conversation.id },
            });
          }
        },
      },
      {
        onError: () => setActionError({ id: item.id, message: "Couldn't open chat. Try again." }),
        onSettled: () => setContinuingId(null),
      },
    );
  };

  const streamCounts = activeStreams.reduce<Record<string, number>>((acc, stream) => {
    acc[stream.id] = 0;
    return acc;
  }, {});

  for (const item of inbox?.items ?? []) {
    const streamId = item.document.stream_id;
    if (streamId && streamCounts[streamId] !== undefined) {
      streamCounts[streamId] += 1;
    }
  }

  const nav = [
    ...BASE_NAV,
    ...(capabilities?.associations ? [{ to: "/suggestions" as const, label: "Suggestions", icon: "link" }] : []),
    ...(capabilities?.triage
      ? [{ to: "/quarantine" as const, label: "Quarantine", icon: "gpp_bad" }]
      : []),
  ];

  return (
    <aside
      style={!collapsed && width != null ? { width } : undefined}
      className={cn(
        "flex h-full shrink-0 flex-col border-r border-outline-variant bg-surface-container-low",
        !resizing && "transition-[width]",
        collapsed ? "w-14" : width == null && "w-rail",
      )}
    >
      <div className="mb-4 border-b border-outline-variant p-gutter">
        {!collapsed ? (
          <div>
            <div className="font-display text-2xl font-bold text-primary">Hermione</div>
            <div className="font-label text-caption uppercase tracking-widest text-on-surface-variant opacity-70">
              Knowledge Workbench
            </div>
          </div>
        ) : (
          <div className="flex justify-center">
            <span className="font-display text-lg font-bold text-primary">H</span>
          </div>
        )}
      </div>

      <nav className="flex-1 overflow-auto px-4">
        <ul className="space-y-1">
          {nav.map((item) => {
            const active =
              item.to === "/"
                ? pathname === "/"
                : pathname === item.to || pathname.startsWith(`${item.to}/`);
            return (
              <li key={item.to}>
                <Link
                  to={item.to}
                  className={cn(
                    "flex items-center gap-3 rounded-lg px-4 py-2.5 font-label text-label-lg transition-all duration-200",
                    active
                      ? "active-nav-item font-bold"
                      : "font-medium text-on-surface-variant hover:bg-surface-container-high hover:text-on-surface",
                    collapsed && "justify-center px-2",
                  )}
                  title={collapsed ? item.label : undefined}
                >
                  <Icon name={item.icon} className="text-xl shrink-0" />
                  {!collapsed && item.label}
                </Link>
              </li>
            );
          })}
        </ul>

        {!collapsed && activeStreams.length > 0 && (
          <div className="mt-10 px-4">
            <p className="mb-3 font-label text-micro font-bold uppercase tracking-widest text-outline">
              Streams
            </p>
            <ul className="space-y-1">
              {activeStreams.map((stream) => {
                const selected = pathname === "/library" && search.stream_id === stream.id;
                return (
                  <li key={stream.id}>
                    <Link
                      to="/library"
                      search={{ stream_id: selected ? undefined : stream.id }}
                      className="flex items-center justify-between py-1.5 font-label text-body-sm text-on-surface-variant transition-colors hover:text-on-surface"
                    >
                      <span className="flex min-w-0 items-center gap-2">
                        <SourceIcon sourceName={stream.kind} streamKind={stream.kind} size="sm" />
                        <span className="truncate">{stream.title ?? stream.url}</span>
                      </span>
                      <span className="font-label text-caption text-outline">{streamCounts[stream.id] ?? 0}</span>
                    </Link>
                  </li>
                );
              })}
            </ul>
          </div>
        )}

        <SavedInboxViews
          views={savedInboxViews.views}
          activeFilters={activeInboxFilters}
          availableStreamIds={availableStreamIds}
          collapsed={collapsed}
          onRestore={restoreSavedView}
          onRename={savedInboxViews.rename}
          onDelete={savedInboxViews.remove}
        />
      </nav>

      {!collapsed && (
        <div className="border-t border-outline-variant px-4 py-3">
          <p className="mb-2 px-2 font-label text-micro font-bold uppercase tracking-widest text-outline">
            Recent Intelligence
          </p>
          {recents.length === 0 ? (
            <p className="px-2 font-label text-body-sm italic text-on-surface-variant">
              No history yet
            </p>
          ) : (
            <ul className="max-h-56 space-y-0.5 overflow-auto">
              {recents.map((item) => (
                <li key={item.id}>
                  <Link
                    to="/intelligence"
                    search={{ mode: item.mode, session: item.id }}
                    className="group flex items-center gap-3 rounded-lg px-2 py-2 transition-colors hover:bg-surface-container-high"
                  >
                    {item.status === "pending" || item.status === "processing" ? (
                      <Icon
                        name="progress_activity"
                        className="shrink-0 animate-spin text-base text-secondary motion-reduce:animate-none"
                      />
                    ) : item.status === "failed" ? (
                      <Icon name="error" className="shrink-0 text-base text-status-failed" />
                    ) : (
                      <Icon
                        name={RECENT_MODE_ICON[item.mode]}
                        className="shrink-0 text-base text-secondary"
                      />
                    )}
                    <span className="min-w-0 flex-1">
                      <span className="block truncate font-label text-body-sm text-on-surface">
                        {item.query}
                      </span>
                      <span className="block truncate font-label text-caption text-outline">
                        {formatRelativeTime(item.updated_at)}
                      </span>
                    </span>
                  </Link>
                  <RecentIntelligenceActions
                    item={item}
                    onAskAgain={askAgain}
                    onContinueAsChat={continueAsChat}
                    askingAgain={redoSession.isPending && redoSession.variables === item.id}
                    continuingAsChat={continuingId === item.id}
                    error={actionError?.id === item.id ? actionError.message : null}
                  />
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      <div className="space-y-1 border-t border-outline-variant p-4">
        {!collapsed ? (
          <Button
            variant="ghost"
            size="sm"
            onClick={onToggleCollapse}
            aria-label="Collapse sidebar"
            className="w-full justify-start"
          >
            <Icon name="chevron_left" className="text-base" />
            Collapse
          </Button>
        ) : (
          <div className="space-y-1">
            <Button
              variant="ghost"
              size="icon"
              onClick={onOpenCommand}
              aria-label="Open command palette"
            >
              <Icon name="keyboard_command_key" className="text-base" />
            </Button>
            <Button
              variant="ghost"
              size="icon"
              onClick={onToggleCollapse}
              aria-label="Expand sidebar"
            >
              <Icon name="chevron_right" className="text-base" />
            </Button>
          </div>
        )}
      </div>
    </aside>
  );
}

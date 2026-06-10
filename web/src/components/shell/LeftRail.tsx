import { Link, useRouterState, useSearch } from "@tanstack/react-router";
import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { useCapabilities, useInbox, useStreams } from "@/data/hooks";
import { useTheme } from "@/hooks/useTheme";
import { cn } from "@/lib/utils";

const BASE_NAV = [
  { to: "/", label: "Inbox", icon: "inbox" },
  { to: "/ask", label: "Ask", icon: "chat_bubble" },
  { to: "/library", label: "Library", icon: "local_library" },
  { to: "/graph", label: "Graph", icon: "hub" },
  { to: "/settings", label: "Settings", icon: "settings" },
] as const;

interface LeftRailProps {
  collapsed: boolean;
  onToggleCollapse: () => void;
  onOpenCommand: () => void;
  onOpenCommandCenter: () => void;
  width?: number;
  resizing?: boolean;
}

export function LeftRail({
  collapsed,
  onToggleCollapse,
  onOpenCommand,
  onOpenCommandCenter,
  width,
  resizing,
}: LeftRailProps) {
  const pathname = useRouterState({ select: (s) => s.location.pathname });
  const { theme } = useTheme();
  const isDark = theme === "dark";
  const search = useSearch({ strict: false }) as Record<string, string | undefined>;
  const { data: streams = [] } = useStreams();
  const { data: capabilities } = useCapabilities({ staleTime: Infinity });
  const { data: inbox } = useInbox("all");
  const activeStreams = streams.filter((s) => s.enabled && s.mode === "inbox");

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
            <div className="font-display text-2xl font-bold text-primary">{isDark ? "Workbench" : "System"}</div>
            <div className="font-label text-caption uppercase tracking-widest text-on-surface-variant opacity-70">
              {isDark ? "Knowledge Management" : "Paper Foundation"}
            </div>
          </div>
        ) : (
          <div className="flex justify-center">
            <span className="font-display text-lg font-bold text-primary">S</span>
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
                      ? cn(
                          "active-left-border bg-surface-container font-bold text-secondary",
                          isDark && "border-r-4 border-primary bg-secondary-container/10 text-primary",
                        )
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
              {activeStreams.map((stream, i) => {
                const selected = search.stream === stream.id;
                return (
                  <li key={stream.id}>
                    <Link
                      to="/"
                      search={{ ...search, segment: "all", stream: selected ? undefined : stream.id }}
                      className="flex items-center justify-between py-1.5 font-label text-body-sm text-on-surface-variant transition-colors hover:text-on-surface"
                    >
                      <span className="flex min-w-0 items-center gap-2">
                        <span
                          className={cn(
                            "h-2 w-2 shrink-0 rounded-full",
                            i % 3 === 0 && "bg-primary",
                            i % 3 === 1 && "bg-secondary",
                            i % 3 === 2 && "bg-on-surface-variant",
                          )}
                        />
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
      </nav>

      <div className="space-y-1 border-t border-outline-variant p-4">
        {!collapsed ? (
          <>
            <button
              type="button"
              onClick={onOpenCommandCenter}
              className="mb-3 flex w-full items-center justify-center gap-2 rounded-lg bg-primary px-4 py-2 font-label text-label-md font-semibold text-primary-foreground transition hover:brightness-110"
            >
              <Icon name="add" className="text-base" />
              New Entry
            </button>
            <button
              type="button"
              className="flex w-full items-center gap-3 rounded-lg px-4 py-2 text-left font-label text-body-sm text-on-surface-variant transition-colors hover:bg-surface-container-high hover:text-on-surface"
            >
              <Icon name="help" className="text-base" />
              Help
            </button>
            <button
              type="button"
              onClick={onOpenCommand}
              className="flex w-full items-center justify-between rounded-full border border-outline-variant bg-surface-container px-3 py-1 font-label text-micro font-bold text-outline transition-colors hover:border-secondary"
            >
              <span className="inline-flex items-center gap-2 text-on-surface-variant">
                <Icon name="keyboard_command_key" className="text-sm" />
                Open command
              </span>
              <span>CMD + K</span>
            </button>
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
          </>
        ) : (
          <div className="space-y-1">
            <Button
              size="icon"
              onClick={onOpenCommandCenter}
              aria-label="New entry"
            >
              <Icon name="add" className="text-base" />
            </Button>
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

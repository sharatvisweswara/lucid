import { Link, useRouterState, useSearch } from "@tanstack/react-router";
import {
  BookOpen,
  ChevronLeft,
  ChevronRight,
  Inbox,
  MessageCircleQuestion,
  Network,
  Settings,
  ShieldAlert,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { useCapabilities, useStreams } from "@/data/hooks";
import { cn } from "@/lib/utils";

const BASE_NAV = [
  { to: "/", label: "Inbox", icon: Inbox },
  { to: "/ask", label: "Ask", icon: MessageCircleQuestion },
  { to: "/library", label: "Library", icon: BookOpen },
  { to: "/entities", label: "Graph", icon: Network },
  { to: "/settings", label: "Settings", icon: Settings },
] as const;

interface LeftRailProps {
  collapsed: boolean;
  onToggleCollapse: () => void;
  width?: number;
  resizing?: boolean;
}

export function LeftRail({ collapsed, onToggleCollapse, width, resizing }: LeftRailProps) {
  const pathname = useRouterState({ select: (s) => s.location.pathname });
  const { data: streams = [] } = useStreams();
  const { data: capabilities } = useCapabilities({ staleTime: Infinity });
  const search = useSearch({ strict: false }) as Record<string, string | undefined>;
  const activeStreams = streams.filter((s) => s.enabled);

  const nav = [
    ...BASE_NAV,
    ...(capabilities?.triage
      ? [{ to: "/quarantine" as const, label: "Quarantine", icon: ShieldAlert }]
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
              Paper Foundation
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
                      ? "active-left-border bg-surface-container font-bold text-secondary"
                      : "font-medium text-on-surface-variant hover:bg-surface-container-high hover:text-on-surface",
                    collapsed && "justify-center px-2",
                  )}
                  title={collapsed ? item.label : undefined}
                >
                  <item.icon className="h-5 w-5 shrink-0" />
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
              {activeStreams.map((stream, i) => (
                <li key={stream.id}>
                  <Link
                    to="/"
                    search={{ ...search, segment: `stream:${stream.id}` }}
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
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        )}
      </nav>

      <div className="border-t border-outline-variant p-4">
        <Button
          variant="ghost"
          size={collapsed ? "icon" : "sm"}
          onClick={onToggleCollapse}
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          className={cn(!collapsed && "w-full justify-start")}
        >
          {collapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronLeft className="h-4 w-4" />}
          {!collapsed && "Collapse"}
        </Button>
      </div>
    </aside>
  );
}

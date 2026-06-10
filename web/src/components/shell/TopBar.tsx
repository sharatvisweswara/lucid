import { Link, useRouterState, useSearch } from "@tanstack/react-router";
import { Icon } from "@/components/ui/icon";
import { Input } from "@/components/ui/input";
import { useInbox, useStreams } from "@/data/hooks";
import { useTheme } from "@/hooks/useTheme";
import { usePatchSearch } from "@/lib/navigation";
import { cn } from "@/lib/utils";

interface TopBarProps {
  title: string;
  onOpenCommand: () => void;
}

const INBOX_TABS = [
  { value: "all", label: "Focus" },
  { value: "archived", label: "Archive" },
  { value: "trash", label: "Trash" },
] as const;

export function TopBar({ title, onOpenCommand }: TopBarProps) {
  const pathname = useRouterState({ select: (s) => s.location.pathname });
  const search = useSearch({ strict: false }) as Record<string, string | undefined>;
  const patchSearch = usePatchSearch();
  const { data: streams = [] } = useStreams();
  const { theme, toggle } = useTheme();
  const { data: inbox } = useInbox("all");
  const activeStreamId = search.stream;
  const activeStream = streams.find((stream) => stream.id === activeStreamId);
  const failing = streams.filter((s) => s.consecutive_failures > 0);
  const inboxMode = pathname === "/";
  const segment = search.segment === "archived" ? "archived" : "all";

  const titleText = inboxMode ? "Knowledge Workbench" : title;
  const isDark = theme === "dark";
  const subtitleText = inboxMode
    ? activeStream?.title ?? activeStream?.url ?? ""
    : failing.length > 0
      ? `${failing.length} stream${failing.length > 1 ? "s" : ""} failing`
      : "";

  return (
    <header className="sticky top-0 z-50 flex h-14 shrink-0 items-center justify-between border-b border-outline-variant bg-surface px-gutter">
      <div className="flex min-w-0 items-center gap-8">
        <div className="min-w-0">
          <h1 className="truncate font-display text-xl font-bold tracking-tight text-primary">{titleText}</h1>
          {subtitleText && (
            <p className="truncate font-label text-micro uppercase tracking-widest text-outline">{subtitleText}</p>
          )}
        </div>
        {inboxMode && (
          <nav className="hidden items-center gap-6 md:flex" aria-label="Inbox views">
            {INBOX_TABS.map((tab) => {
              const active = tab.value === "trash" ? false : segment === tab.value;
              return (
                <button
                  key={tab.value}
                  type="button"
                  className={cn(
                    "border-b-2 pb-1 font-label text-body-sm transition-colors",
                    active
                      ? "border-secondary font-bold text-secondary"
                      : "border-transparent font-medium text-on-surface-variant hover:text-on-surface",
                    tab.value === "trash" && "opacity-60",
                  )}
                  onClick={() => {
                    if (tab.value === "trash") return;
                    patchSearch({ segment: tab.value, selected: undefined });
                  }}
                >
                  {tab.label}
                </button>
              );
            })}
          </nav>
        )}
      </div>
      <div className="flex items-center gap-3">
        {inboxMode ? (
          <div className="hidden items-center gap-3 xl:flex">
            <button
              type="button"
              className={cn(
                "inline-flex h-8 items-center rounded-full border border-outline-variant bg-surface-container px-3 font-label text-body-sm text-on-surface-variant hover:border-secondary",
                isDark && "bg-surface-container-low border-outline-variant/70",
              )}
              onClick={onOpenCommand}
            >
              <Icon name="search" className="mr-2 text-base text-outline" />
              Search knowledge...
            </button>
            <button
              type="button"
              className={cn(
                "inline-flex h-8 items-center rounded-full bg-secondary px-6 font-label text-body-sm font-bold text-on-secondary transition-transform hover:scale-[1.02]",
                isDark && "bg-primary text-on-primary",
              )}
            >
              Execute
            </button>
            <button
              type="button"
              className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-on-surface-variant hover:text-secondary"
            >
              <Icon name="refresh" className="text-base" />
            </button>
            <button
              type="button"
              className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-on-surface-variant hover:text-secondary"
            >
              <Icon name="filter_list" className="text-base" />
            </button>
          </div>
        ) : (
          <div className="hidden w-72 xl:block">
            <Input
              value={search.q ?? ""}
              readOnly
              onClick={onOpenCommand}
              className="h-8 cursor-pointer"
              placeholder="Search knowledge..."
            />
          </div>
        )}
        {inboxMode ? (
          <span className="inline-flex h-8 items-center rounded-full border border-outline-variant px-3 font-label text-micro font-bold text-outline">
            {inbox?.items.length ?? 0} items
          </span>
        ) : (
          <Link
            to="/"
            className="inline-flex h-8 items-center rounded-full border border-outline-variant px-3 font-label text-body-sm text-on-surface-variant hover:border-secondary hover:text-on-surface"
          >
            Inbox
          </Link>
        )}
        {failing.length > 0 && (
          <span
            className="inline-flex items-center gap-1 rounded-full border border-error/20 bg-error-container px-2 py-0.5 font-label text-micro font-bold text-status-failed"
            title={failing.map((s) => s.title ?? s.url).join(", ")}
          >
            <Icon name="warning" className="text-xs" />
            {failing.length}
          </span>
        )}
        <button
          type="button"
          onClick={toggle}
          className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-on-surface-variant hover:bg-surface-container-high hover:text-on-surface"
          aria-label="Toggle theme"
        >
          {theme === "dark" ? <Icon name="light_mode" className="text-base" /> : <Icon name="dark_mode" className="text-base" />}
        </button>
      </div>
    </header>
  );
}

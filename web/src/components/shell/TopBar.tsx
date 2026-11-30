import { Link, useRouterState, useSearch } from "@tanstack/react-router";
import { GoBackButton } from "./GoBackButton";
import { ActivityIndicator } from "@/components/activity/ActivityIndicator";
import { Icon } from "@/components/ui/icon";
import { useInbox, useStreams } from "@/data/hooks";
import { useTheme } from "@/hooks/useTheme";
import { usePatchSearch } from "@/lib/navigation";
import { cn } from "@/lib/utils";
import { getThemeDefinition } from "@/theme/theme.runtime";

interface TopBarProps {
  title: string;
  onOpenCommandCenter: () => void;
}

const INBOX_TABS = [
  { value: "all", label: "Focus" },
  { value: "snoozed", label: "Snoozed" },
  { value: "archived", label: "Archive" },
] as const;

export function TopBar({ title, onOpenCommandCenter }: TopBarProps) {
  const pathname = useRouterState({ select: (s) => s.location.pathname });
  const search = useSearch({ strict: false }) as Record<string, string | undefined>;
  const patchSearch = usePatchSearch();
  const { data: streams = [] } = useStreams();
  const { theme, toggle } = useTheme();
  const themeDefinition = getThemeDefinition(theme);
  const { data: inbox } = useInbox("all");
  const activeStreamId = search.stream;
  const activeStream = streams.find((stream) => stream.id === activeStreamId);
  const failing = streams.filter((s) => s.consecutive_failures > 0);
  const inboxMode = pathname === "/";
  const segment = search.segment === "archived" || search.segment === "snoozed" ? search.segment : "all";

  const darkAppearance = themeDefinition.meta.appearance === "dark";
  const subtitleText = inboxMode
    ? activeStream?.title ?? activeStream?.url ?? ""
    : failing.length > 0
      ? `${failing.length} stream${failing.length > 1 ? "s" : ""} failing`
      : "";

  return (
    <header className="sticky top-0 z-50 flex h-14 shrink-0 items-center justify-between border-b border-outline-variant bg-surface px-3 sm:px-gutter">
      <div className="flex min-w-0 items-center gap-3 sm:gap-8">
        <GoBackButton />
        <div className="min-w-0">
          {!inboxMode && (
            <h1 className="truncate font-display text-xl font-bold tracking-tight text-primary">{title}</h1>
          )}
          {subtitleText && (
            <p className="truncate font-label text-micro uppercase tracking-widest text-outline">{subtitleText}</p>
          )}
        </div>
        {inboxMode && (
          <nav className="hidden items-center gap-6 md:flex" aria-label="Inbox views">
            {INBOX_TABS.map((tab) => {
              const active = segment === tab.value;
              return (
                <button
                  key={tab.value}
                  type="button"
                  className={cn(
                    "border-b-2 pb-1 font-label text-body-sm transition-colors",
                    active
                      ? "border-secondary font-bold text-secondary"
                      : "border-transparent font-medium text-on-surface-variant hover:text-on-surface",
                  )}
                  onClick={() => {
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
      <div className="flex shrink-0 items-center gap-1 sm:gap-3">
        <ActivityIndicator />
        <button
          type="button"
          onClick={onOpenCommandCenter}
          aria-label="New Entry"
          className="inline-flex h-8 items-center gap-2 rounded-lg bg-primary px-2 sm:px-4 font-label text-label-md font-semibold text-primary-foreground transition hover:brightness-110"
        >
          <Icon name="add" className="text-base" />
          <span className="hidden sm:inline">New Entry</span>
        </button>
        {inboxMode ? (
          <span className="hidden h-8 items-center rounded-full border border-outline-variant px-3 font-label text-micro sm:inline-flex font-bold text-outline">
            {inbox?.items.length ?? 0} items
          </span>
        ) : (
          <Link
            to="/"
            className="hidden h-8 items-center rounded-full border border-outline-variant px-3 font-label text-body-sm sm:inline-flex text-on-surface-variant hover:border-secondary hover:text-on-surface"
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
          {darkAppearance ? <Icon name="light_mode" className="text-base" /> : <Icon name="dark_mode" className="text-base" />}
        </button>
      </div>
    </header>
  );
}

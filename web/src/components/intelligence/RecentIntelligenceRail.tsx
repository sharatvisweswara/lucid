import { Icon } from "@/components/ui/icon";
import { useRecentIntelligence } from "@/data/hooks";
import type { IntelligenceMode, RecentIntelligenceItem } from "@/data/types";
import { cn } from "@/lib/utils";

interface RecentIntelligenceRailProps {
  activeMode: IntelligenceMode;
  activeQuery: string;
  onSelect: (item: RecentIntelligenceItem) => void;
}

const MODE_ICONS: Record<IntelligenceMode, string> = {
  ask: "chat_bubble",
  search: "search",
  chat: "forum",
};

function relativeTime(isoString: string): string {
  const diffMs = Date.now() - new Date(isoString).getTime();
  const diffMinutes = Math.floor(diffMs / 60_000);
  const diffHours = Math.floor(diffMs / 3_600_000);
  const diffDays = Math.floor(diffMs / 86_400_000);

  if (diffMinutes < 60) return `${diffMinutes}m ago`;
  if (diffHours < 24) return `${diffHours}h ago`;
  if (diffDays === 1) return "Yesterday";
  return `${diffDays}d ago`;
}

export function RecentIntelligenceRail({
  activeMode,
  activeQuery,
  onSelect,
}: RecentIntelligenceRailProps) {
  const { data: items = [], isLoading } = useRecentIntelligence();

  return (
    <div className="hidden md:flex flex-col h-full w-[220px] shrink-0 overflow-y-auto border-r border-outline-variant bg-surface-container-lowest">
      <div className="flex items-center gap-2 px-3 py-3 sticky top-0 bg-surface-container-lowest z-10">
        <Icon name="history" className="text-sm text-on-surface-variant" />
        <span className="font-label text-micro font-bold uppercase tracking-widest text-on-surface-variant">
          Recent
        </span>
      </div>

      {!isLoading && items.length === 0 && (
        <p className="px-3 py-2 font-body text-body-sm text-on-surface-variant italic">
          No history yet
        </p>
      )}

      <ul className="flex flex-col">
        {items.map((item) => {
          const isActive =
            item.mode === activeMode && item.query === activeQuery;
          return (
            <li key={item.id}>
              <button
                type="button"
                className={cn(
                  "w-full text-left px-3 py-2.5 border-l-2 transition-colors hover:bg-surface-container-low",
                  isActive
                    ? "border-secondary bg-surface-container-low"
                    : "border-transparent",
                )}
                onClick={() => onSelect(item)}
              >
                <div className="flex items-center gap-1.5 mb-0.5">
                  <Icon
                    name={MODE_ICONS[item.mode]}
                    className="text-sm text-on-surface-variant shrink-0"
                  />
                  <span className="font-label text-micro uppercase text-on-surface-variant">
                    {item.mode}
                  </span>
                  <span className="ml-auto font-label text-micro text-on-surface-variant shrink-0">
                    {relativeTime(item.updated_at)}
                  </span>
                </div>
                <p className="font-body text-body font-bold text-on-surface truncate">
                  {item.query}
                </p>
                <p className="font-body text-body-sm text-on-surface-variant line-clamp-2 mt-0.5">
                  {item.preview}
                </p>
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

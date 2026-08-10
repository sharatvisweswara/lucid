import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import type { RecentIntelligenceItem } from "@/data/types";

interface RecentIntelligenceActionsProps {
  item: RecentIntelligenceItem;
  onAskAgain: (item: RecentIntelligenceItem) => void;
  onContinueAsChat: (item: RecentIntelligenceItem) => void;
  askingAgain?: boolean;
  continuingAsChat?: boolean;
  error?: string | null;
}

function isQuerySession(item: RecentIntelligenceItem) {
  return item.mode === "ask" || item.mode === "search";
}

export function RecentIntelligenceActions({
  item,
  onAskAgain,
  onContinueAsChat,
  askingAgain = false,
  continuingAsChat = false,
  error = null,
}: RecentIntelligenceActionsProps) {
  const canAskAgain = isQuerySession(item) && (item.status === "ready" || item.status === "failed");
  const canContinueAsChat = isQuerySession(item) && item.status === "ready";

  if (!canAskAgain && !canContinueAsChat) return null;

  return (
    <div className="flex flex-wrap gap-1 px-2 pb-2" onClick={(event) => event.stopPropagation()}>
      {canAskAgain && (
        <Button
          type="button"
          variant="ghost"
          size="sm"
          onClick={() => onAskAgain(item)}
          disabled={askingAgain || continuingAsChat}
          aria-label={`Ask again: ${item.query}`}
        >
          <Icon name="refresh" className="text-base" />
          {askingAgain ? "Asking again…" : "Ask again"}
        </Button>
      )}
      {canContinueAsChat && (
        <Button
          type="button"
          variant="ghost"
          size="sm"
          onClick={() => onContinueAsChat(item)}
          disabled={askingAgain || continuingAsChat}
          aria-label={`Continue as chat: ${item.query}`}
        >
          <Icon name="forum" className="text-base" />
          {continuingAsChat ? "Opening chat…" : "Continue as chat"}
        </Button>
      )}
      {error && (
        <p className="basis-full px-1 text-caption text-status-failed" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}

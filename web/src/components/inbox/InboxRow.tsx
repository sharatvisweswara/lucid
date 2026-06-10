import { SourceIcon, formatRelativeTime, originLabel } from "@/components/shared/SourceIcon";
import { StatusMarker } from "@/components/shared/StatusMarker";
import { TriageBadges } from "@/components/shared/TriageBadges";
import type { InboxItem } from "@/data/types";
import { cn, unescapeMarkdown } from "@/lib/utils";

interface InboxRowProps {
  item: InboxItem;
  selected: boolean;
  onClick: () => void;
  showClassifier?: boolean;
}

export function InboxRow({ item, selected, onClick, showClassifier }: InboxRowProps) {
  const { document: doc, archived_at, triage_labels, snippet, classifier_score } = item;
  const isArchived = archived_at !== null;
  const origin = originLabel(doc.source_meta);
  const subtitleText = doc.summary?.summary?.trim() || snippet?.trim() || undefined;
  const showMetaRow =
    doc.status !== "ready" ||
    triage_labels.length > 0 ||
    (showClassifier && classifier_score !== undefined);
  const sourceLabel = origin || doc.source_name;

  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        "group flex w-full flex-col border-b border-outline-variant px-5 py-4 text-left transition-colors",
        selected
          ? "active-left-border cursor-pointer bg-surface-container-low"
          : "cursor-pointer hover:bg-surface-container",
        isArchived && "opacity-60",
      )}
    >
      <div className="mb-2 flex items-center justify-between gap-3">
        <div className="flex min-w-0 items-center gap-2">
          <SourceIcon sourceName={doc.source_name} streamKind={doc.stream_kind} />
          <span className="truncate font-label text-micro font-bold uppercase tracking-wider text-outline">
            {sourceLabel}
          </span>
        </div>
        <span className="font-label text-micro text-outline">{formatRelativeTime(doc.created_at)}</span>
      </div>

      <h3 className="line-clamp-2 font-display text-lg font-bold leading-snug text-on-surface transition-colors group-hover:text-secondary">
        {unescapeMarkdown(doc.title ?? "")}
      </h3>

      {subtitleText && (
        <p className="mt-1.5 line-clamp-1 font-body text-sm leading-relaxed text-on-surface-variant">
          {subtitleText}
        </p>
      )}

      {showMetaRow && (
        <div className="mt-3 flex flex-wrap items-center gap-1.5">
          <StatusMarker status={doc.status} />
          <TriageBadges labels={triage_labels} />
          {showClassifier && classifier_score !== undefined && (
            <span className="font-label text-micro text-outline">
              score {(classifier_score * 100).toFixed(0)}%
            </span>
          )}
        </div>
      )}
    </button>
  );
}

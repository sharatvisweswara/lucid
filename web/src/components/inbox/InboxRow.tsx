import { SourceIcon, formatRelativeTime, originLabel } from "@/components/shared/SourceIcon";
import { StatusMarker } from "@/components/shared/StatusMarker";
import { TriageBadges } from "@/components/shared/TriageBadges";
import type { InboxItem } from "@/data/types";
import { cn } from "@/lib/utils";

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
  const snippetText = snippet?.trim();
  const showMetaRow =
    doc.status !== "ready" ||
    triage_labels.length > 0 ||
    (showClassifier && classifier_score !== undefined);

  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        "group flex w-full flex-col border-b border-outline-variant px-5 py-3 text-left transition-colors",
        selected
          ? "active-left-border cursor-pointer bg-surface-container-low"
          : "cursor-pointer hover:bg-surface-container",
        isArchived && "opacity-60",
      )}
    >
      <div className="mb-0 flex items-start justify-between gap-3">
        <div className="flex min-w-0 items-start gap-1.5">
          <SourceIcon sourceName={doc.source_name} streamKind={doc.stream_kind} />
          <h3 className="line-clamp-2 font-label text-label-lg font-medium leading-snug text-on-surface transition-colors group-hover:text-secondary">
            {doc.title}
          </h3>
        </div>
        <span className="flex shrink-0 items-center gap-1.5">
          <span className="font-label text-micro text-outline">
            {formatRelativeTime(doc.created_at)}
          </span>
        </span>
      </div>
      {snippetText && (
        <p className="mt-0.5 line-clamp-2 font-label text-small leading-relaxed text-on-surface-variant">
          {origin && (
            <span className="mr-1 align-middle font-label text-micro font-bold uppercase tracking-wider text-outline">
              {origin}
            </span>
          )}
          {snippetText}
        </p>
      )}
      {showMetaRow && (
        <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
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

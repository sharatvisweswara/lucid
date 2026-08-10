import { SourceIcon } from "@/components/shared/SourceIcon";
import { StatusMarker } from "@/components/shared/StatusMarker";
import { TriageBadges } from "@/components/shared/TriageBadges";
import { TriageExplanation } from "@/components/shared/TriageExplanation";
import type { ReactNode } from "react";
import type { Document, TriageLabel } from "@/data/types";
import { cn, formatRelativeTime, originLabel, unescapeMarkdown } from "@/lib/utils";

interface DocumentRowProps {
  document: Document;
  selected: boolean;
  marked?: boolean;
  onClick: (event: { shiftKey: boolean }) => void;
  triage_labels?: TriageLabel[];
  archived_at?: string | null;
  snippet?: string;
  classifier_score?: number;
  decided_by_rule?: string;
  showClassifier?: boolean;
  action?: ReactNode;
}

export function DocumentRow({
  document: doc,
  selected,
  marked = false,
  onClick,
  triage_labels,
  archived_at,
  snippet,
  classifier_score,
  decided_by_rule,
  showClassifier,
  action,
}: DocumentRowProps) {
  const isArchived = archived_at != null;
  const origin = originLabel(doc.source_meta);
  const subtitleText = doc.summary?.summary?.trim() || snippet?.trim() || undefined;
  const labels = triage_labels ?? [];
  const hasTriageExplanation = classifier_score !== undefined || Boolean(decided_by_rule);
  const showMetaRow =
    doc.status !== "ready" ||
    labels.length > 0 ||
    (showClassifier && classifier_score !== undefined) ||
    hasTriageExplanation;
  const sourceLabel = origin || doc.source_name;

  return (
    <div
      role="option"
      tabIndex={0}
      aria-selected={marked}
      aria-label={`${unescapeMarkdown(doc.title ?? "Untitled document")}${marked ? " — marked for bulk action" : ""}`}
      onClick={onClick}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          onClick(e);
        }
      }}
      className={cn(
        "group flex w-full flex-col border-b border-outline-variant px-5 py-4 text-left transition-colors",
        selected
          ? "active-left-border cursor-pointer bg-surface-container-low"
          : "cursor-pointer hover:bg-surface-container",
        isArchived && "opacity-60",
        marked && "bg-primary-container/40 ring-1 ring-inset ring-primary",
      )}
    >
      <div className="mb-2 flex items-center justify-between gap-3">
        <div className="flex min-w-0 items-center gap-2">
          <SourceIcon sourceName={doc.source_name} streamKind={doc.stream_kind} />
          <span className="truncate font-label text-micro font-bold uppercase tracking-wider text-outline">
            {sourceLabel}
          </span>
        </div>
        <div className="flex items-center gap-3">
          {action}
          {marked && <span className="font-label text-micro font-bold text-primary">Marked</span>}
          <span className="font-label text-micro text-outline">
            {formatRelativeTime(doc.created_at)}
          </span>
        </div>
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
          {labels.length > 0 && <TriageBadges labels={labels} />}
          {showClassifier && classifier_score !== undefined && (
            <span className="font-label text-micro text-outline">
              score {(classifier_score * 100).toFixed(0)}%
            </span>
          )}
          <TriageExplanation
            labels={labels}
            classifierScore={classifier_score}
            decidedByRule={decided_by_rule}
          />
        </div>
      )}

      {doc.status === "failed" && doc.error_message && (
        <p className="mt-2 line-clamp-2 font-body text-sm text-status-failed">
          {doc.error_message}
        </p>
      )}
    </div>
  );
}

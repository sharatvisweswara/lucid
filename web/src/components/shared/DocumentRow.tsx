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
  compact?: boolean;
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
  compact = false,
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
        "group flex w-full flex-col border-b border-outline-variant text-left transition-colors",
        compact ? "px-4 py-2.5" : "px-5 py-4",
        selected
          ? "active-left-border cursor-pointer bg-surface-container-low"
          : "cursor-pointer hover:bg-surface-container",
        isArchived && "opacity-60",
        marked && "bg-primary-container/40 ring-1 ring-inset ring-primary",
      )}
    >
      <div className={cn("flex items-center justify-between gap-3", compact ? "mb-1" : "mb-2")}>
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

      <h3
        className={cn(
          "font-display font-bold text-on-surface transition-colors group-hover:text-secondary",
          compact ? "line-clamp-1 text-base leading-snug" : "line-clamp-2 text-lg leading-snug",
        )}
      >
        {unescapeMarkdown(doc.title ?? "")}
      </h3>

      {subtitleText && (
        <p
          className={cn(
            "line-clamp-1 font-body text-sm text-on-surface-variant",
            compact ? "mt-1 leading-normal" : "mt-1.5 leading-relaxed",
          )}
        >
          {subtitleText}
        </p>
      )}

      {showMetaRow && (
        <div className={cn("flex flex-wrap items-center gap-1.5", compact ? "mt-1.5" : "mt-3")}>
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
        <p className={cn("line-clamp-2 font-body text-sm text-status-failed", compact ? "mt-1" : "mt-2")}>
          {doc.error_message}
        </p>
      )}
    </div>
  );
}

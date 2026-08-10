import { Icon } from "@/components/ui/icon";
import type { TriageLabel } from "@/data/types";
import { cn } from "@/lib/utils";

const LABEL_NAMES: Record<TriageLabel, string> = {
  urgent: "Urgent",
  "needs-reply": "Needs reply",
  informational: "Informational",
  promotional: "Promotional",
};

interface TriageExplanationProps {
  labels: TriageLabel[];
  classifierScore?: number;
  decidedByRule?: string;
}

function formatScore(score: number): string {
  return `${(score * 100).toFixed(0)}%`;
}

export function TriageExplanation({
  labels,
  classifierScore,
  decidedByRule,
}: TriageExplanationProps) {
  const hasRecordedRationale = classifierScore !== undefined || Boolean(decidedByRule);
  if (labels.length === 0 && !hasRecordedRationale) return null;

  const labelText = labels.map((label) => LABEL_NAMES[label]).join(", ");
  const triggerLabel = labelText
    ? `Why this item has triage labels: ${labelText}`
    : "Why this item was triaged";

  return (
    <details
      className="relative shrink-0"
      onClick={(event) => event.stopPropagation()}
      onKeyDown={(event) => {
        if (event.key === "Enter" || event.key === " ") event.stopPropagation();
      }}
    >
      <summary
        aria-label={triggerLabel}
        className={cn(
          "flex h-6 w-6 cursor-pointer list-none items-center justify-center rounded-full",
          "text-outline transition-colors hover:bg-surface-container-high hover:text-primary",
          "focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary",
          "[&::-webkit-details-marker]:hidden",
        )}
        title={triggerLabel}
      >
        <Icon name="help_outline" className="text-base" />
        <span className="sr-only">{triggerLabel}</span>
      </summary>
      <div
        role="dialog"
        aria-label="Triage explanation"
        className="absolute right-0 top-8 z-20 w-64 rounded-lg border border-outline-variant bg-surface p-3 text-left shadow-raised"
      >
        <p className="font-label text-caption font-bold text-on-surface">Triage explanation</p>
        {labels.length > 0 && (
          <p className="mt-2 font-label text-caption text-on-surface-variant">
            Labels: {labelText}
          </p>
        )}
        {classifierScore !== undefined && (
          <p className="mt-1 font-label text-caption text-on-surface-variant">
            Classifier score: <span className="font-mono text-on-surface">{formatScore(classifierScore)}</span>
          </p>
        )}
        {decidedByRule && (
          <p className="mt-1 font-label text-caption text-on-surface-variant">
            Matched rule: <code className="break-all text-on-surface">{decidedByRule}</code>
          </p>
        )}
        {!hasRecordedRationale && (
          <p className="mt-2 font-label text-caption text-on-surface-variant">
            Classifier rationale unavailable — no score or matched rule was recorded.
          </p>
        )}
      </div>
    </details>
  );
}

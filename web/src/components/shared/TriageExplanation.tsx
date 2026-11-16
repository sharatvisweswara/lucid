import * as Popover from "@radix-ui/react-popover";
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
    <Popover.Root>
      <Popover.Trigger asChild>
        <button
          type="button"
          onClick={(event) => event.stopPropagation()}
          onKeyDown={(event) => {
            if (event.key === "Enter" || event.key === " ") event.stopPropagation();
          }}
          aria-label={triggerLabel}
          className={cn(
            "flex h-6 w-6 shrink-0 cursor-pointer items-center justify-center rounded-full",
            "text-outline transition-colors hover:bg-surface-container-high hover:text-primary",
            "focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary",
          )}
          title={triggerLabel}
        >
          <Icon name="help_outline" className="text-base" />
          <span className="sr-only">{triggerLabel}</span>
        </button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          side="right"
          align="start"
          sideOffset={8}
          collisionPadding={12}
          onClick={(event) => event.stopPropagation()}
          onKeyDown={(event) => event.stopPropagation()}
          aria-label="Triage explanation"
          className="z-50 w-64 max-w-[calc(100vw-24px)] max-h-[var(--radix-popover-content-available-height)] overflow-y-auto rounded-lg border border-outline-variant bg-surface p-3 text-left shadow-raised"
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
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}

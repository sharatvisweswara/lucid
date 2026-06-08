import { Badge } from "@/components/ui/badge";
import type { TriageLabel } from "@/data/types";

const LABELS: Record<TriageLabel, string> = {
  urgent: "Urgent",
  "needs-reply": "Needs reply",
  informational: "Info",
  promotional: "Promo",
};

export function TriageBadges({ labels }: { labels: TriageLabel[] }) {
  if (labels.length === 0) return null;
  return (
    <span className="flex shrink-0 flex-wrap gap-1">
      {labels.map((label) => (
        <Badge key={label} variant={label}>
          {LABELS[label]}
        </Badge>
      ))}
    </span>
  );
}

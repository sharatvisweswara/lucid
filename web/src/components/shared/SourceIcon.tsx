import { cn, formatRelativeTime } from "@/lib/utils";
import {
  resolveSourceKind,
  sourceKindColorClass,
  SOURCE_KIND_REGISTRY,
} from "@/lib/registries/sourceKind";

interface SourceIconProps {
  sourceName: string;
  streamKind?: string | null;
  size?: "sm" | "md";
  className?: string;
}

export function SourceIcon({ sourceName, streamKind, size = "sm", className }: SourceIconProps) {
  const kind = resolveSourceKind(sourceName, streamKind);
  const config = SOURCE_KIND_REGISTRY[kind];
  const Icon = config.icon;
  const dim = size === "sm" ? "h-4 w-4" : "h-5 w-5";
  const box = size === "sm" ? "h-6 w-6" : "h-7 w-7";

  return (
    <span
      className={cn(
        "inline-flex shrink-0 items-center justify-center rounded-sm",
        box,
        sourceKindColorClass(config.colorRole),
        className,
      )}
      title={config.label}
    >
      <Icon className={dim} aria-hidden />
    </span>
  );
}

export function originLabel(sourceMeta: Record<string, unknown>): string {
  if (typeof sourceMeta.from === "string") return sourceMeta.from;
  if (typeof sourceMeta.feed_title === "string") return sourceMeta.feed_title;
  if (typeof sourceMeta.organizer === "string") return sourceMeta.organizer;
  if (typeof sourceMeta.url === "string") {
    try {
      return new URL(sourceMeta.url).hostname;
    } catch {
      return sourceMeta.url;
    }
  }
  if (typeof sourceMeta.filename === "string") return sourceMeta.filename;
  return "";
}

export { formatRelativeTime };

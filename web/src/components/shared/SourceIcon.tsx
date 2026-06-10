import { Icon } from "@/components/ui/icon";
import { cn } from "@/lib/utils";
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
  const iconSize = size === "sm" ? "text-base" : "text-xl";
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
      <Icon name={config.icon} className={iconSize} />
    </span>
  );
}



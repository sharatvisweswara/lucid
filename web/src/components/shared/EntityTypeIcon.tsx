import { Icon } from "@/components/ui/icon";
import { cn } from "@/lib/utils";

interface EntityTypeIconProps {
  entityType: string;
  className?: string;
}

const ENTITY_TYPE_ICON_MAP: Record<string, string> = {
  person: "person",
  organization: "business",
  event: "calendar_today",
  project: "view_kanban",
  technology: "memory",
  location: "location_on",
};

export function EntityTypeIcon({ entityType, className }: EntityTypeIconProps) {
  const normalizedType = entityType.trim().toLowerCase();
  const iconName = ENTITY_TYPE_ICON_MAP[normalizedType] ?? "label";
  const label = entityType.trim() || "unknown";

  return (
    <span
      className={cn(
        "inline-flex min-w-0 items-center gap-1.5 font-label text-caption text-on-surface-variant",
        className,
      )}
    >
      <Icon name={iconName} className="text-sm shrink-0" />
      <span className="truncate">{label}</span>
    </span>
  );
}

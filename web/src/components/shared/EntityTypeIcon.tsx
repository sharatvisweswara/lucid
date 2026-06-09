import type { LucideIcon } from "lucide-react";
import { Building2, Calendar, Cpu, FolderKanban, MapPin, Tag, User } from "lucide-react";
import { cn } from "@/lib/utils";

interface EntityTypeIconProps {
  entityType: string;
  className?: string;
}

const ENTITY_TYPE_ICON_MAP: Record<string, LucideIcon> = {
  person: User,
  organization: Building2,
  event: Calendar,
  project: FolderKanban,
  technology: Cpu,
  location: MapPin,
};

export function EntityTypeIcon({ entityType, className }: EntityTypeIconProps) {
  const normalizedType = entityType.trim().toLowerCase();
  const Icon = ENTITY_TYPE_ICON_MAP[normalizedType] ?? Tag;
  const label = entityType.trim() || "unknown";

  return (
    <span
      className={cn(
        "inline-flex min-w-0 items-center gap-1.5 font-label text-caption text-on-surface-variant",
        className,
      )}
    >
      <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden />
      <span className="truncate">{label}</span>
    </span>
  );
}

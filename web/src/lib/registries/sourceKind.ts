import {
  Calendar,
  FileText,
  GitBranch,
  Link,
  Mail,
  Pencil,
  Rss,
  SquareKanban,
  type LucideIcon,
} from "lucide-react";

export type SourceKind =
  | "document"
  | "url"
  | "note"
  | "email"
  | "rss"
  | "calendar"
  | "github"
  | "jira";

export type ColorRole =
  | "neutral-strong"
  | "accent"
  | "green"
  | "blue"
  | "orange"
  | "purple"
  | "neutral"
  | "blue-deep"
  | "github"
  | "email"
  | "rss";

export interface SourceKindConfig {
  icon: LucideIcon;
  colorRole: ColorRole;
  label: string;
}

export const SOURCE_KIND_REGISTRY: Record<SourceKind, SourceKindConfig> = {
  document: { icon: FileText, colorRole: "neutral-strong", label: "Document" },
  url: { icon: Link, colorRole: "accent", label: "URL" },
  note: { icon: Pencil, colorRole: "green", label: "Note" },
  email: { icon: Mail, colorRole: "email", label: "Email" },
  rss: { icon: Rss, colorRole: "rss", label: "RSS" },
  calendar: { icon: Calendar, colorRole: "purple", label: "Calendar" },
  github: { icon: GitBranch, colorRole: "github", label: "GitHub" },
  jira: { icon: SquareKanban, colorRole: "blue-deep", label: "Jira" },
};

const COLOR_ROLE_CLASSES: Record<ColorRole, string> = {
  "neutral-strong": "text-on-surface-variant bg-surface-container-high",
  accent: "text-secondary bg-surface-container",
  green: "text-status-ready bg-surface-container-high",
  blue: "text-triage-informational bg-surface-container",
  orange: "text-secondary bg-secondary-container/20",
  purple: "text-on-surface-variant bg-surface-container-highest",
  neutral: "text-on-surface-variant bg-surface-container",
  "blue-deep": "text-primary bg-surface-container-high",
  github: "text-source-github bg-surface-container",
  email: "text-source-email bg-surface-container",
  rss: "text-source-rss bg-surface-container",
};

export function sourceKindColorClass(role: ColorRole): string {
  return COLOR_ROLE_CLASSES[role];
}

const SOURCE_NAME_TO_KIND: Record<string, SourceKind> = {
  document: "document",
  url: "url",
  note: "note",
  email: "email",
  rss: "rss",
  calendar: "calendar",
  github: "github",
  jira: "jira",
};

const STREAM_KIND_TO_SOURCE: Record<string, SourceKind> = {
  rss: "rss",
  email: "email",
  calendar: "calendar",
  github: "github",
  jira: "jira",
};

export function resolveSourceKind(
  sourceName: string,
  streamKind?: string | null,
): SourceKind {
  if (streamKind && streamKind in STREAM_KIND_TO_SOURCE) {
    return STREAM_KIND_TO_SOURCE[streamKind]!;
  }
  return SOURCE_NAME_TO_KIND[sourceName] ?? "document";
}

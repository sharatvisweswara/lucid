export type SourceKind =
  | "document"
  | "url"
  | "note"
  | "email"
  | "rss"
  | "calendar"
  | "github"
  | "jira"
  | "slack"
  | "privacy"
  | "plaid"
  | "teller";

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
  | "slack"
  | "rss";

export interface SourceKindConfig {
  icon: string;
  colorRole: ColorRole;
  label: string;
}

export const SOURCE_KIND_REGISTRY: Record<SourceKind, SourceKindConfig> = {
  document: { icon: "description", colorRole: "neutral-strong", label: "Document" },
  url: { icon: "link", colorRole: "accent", label: "URL" },
  note: { icon: "edit", colorRole: "green", label: "Note" },
  email: { icon: "mail", colorRole: "email", label: "Email" },
  rss: { icon: "rss_feed", colorRole: "rss", label: "RSS" },
  calendar: { icon: "calendar_today", colorRole: "purple", label: "Calendar" },
  github: { icon: "account_tree", colorRole: "github", label: "GitHub" },
  jira: { icon: "view_kanban", colorRole: "blue-deep", label: "Jira" },
  slack: { icon: "forum", colorRole: "purple", label: "Slack" },
  privacy: { icon: "credit_card", colorRole: "green", label: "Privacy" },
  plaid: { icon: "account_balance", colorRole: "blue", label: "Plaid" },
  teller: { icon: "account_balance", colorRole: "blue", label: "Teller (archived)" },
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
  slack: "text-on-surface-variant bg-surface-container-highest",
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
  slack: "slack",
  privacy: "privacy",
  plaid: "plaid",
  teller: "teller",
};

const STREAM_KIND_TO_SOURCE: Record<string, SourceKind> = {
  rss: "rss",
  email: "email",
  calendar: "calendar",
  github: "github",
  jira: "jira",
  slack: "slack",
  privacy: "privacy",
  plaid: "plaid",
  teller: "teller",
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

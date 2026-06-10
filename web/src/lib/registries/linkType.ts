export type LinkType =
  | "same-topic"
  | "supports"
  | "contradicts"
  | "references"
  | "reply-to"
  | "github-jira";

export interface LinkTypeConfig {
  icon: string;
  colorClass: string;
  label: string;
  available: boolean;
}

export const LINK_TYPE_REGISTRY: Record<LinkType, LinkTypeConfig> = {
  "same-topic": {
    icon: "compare",
    colorClass: "text-on-surface-variant",
    label: "Same topic",
    available: true,
  },
  supports: {
    icon: "thumb_up",
    colorClass: "text-secondary",
    label: "Supports",
    available: false,
  },
  contradicts: {
    icon: "thumb_down",
    colorClass: "text-status-failed",
    label: "Contradicts",
    available: false,
  },
  references: {
    icon: "format_quote",
    colorClass: "text-outline",
    label: "References",
    available: false,
  },
  "reply-to": {
    icon: "reply",
    colorClass: "text-source-email",
    label: "Reply to",
    available: false,
  },
  "github-jira": {
    icon: "link",
    colorClass: "text-source-github",
    label: "GitHub ↔ Jira",
    available: true,
  },
};

const FALLBACK: LinkTypeConfig = {
  icon: "help",
  colorClass: "text-outline",
  label: "Unknown",
  available: false,
};

export function resolveLinkType(linkType: string): LinkTypeConfig & { raw: string } {
  const known = LINK_TYPE_REGISTRY[linkType as LinkType];
  if (known) return { ...known, raw: linkType };
  return { ...FALLBACK, label: linkType, raw: linkType };
}

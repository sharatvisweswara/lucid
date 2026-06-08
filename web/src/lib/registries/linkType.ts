import {
  GitCompare,
  HelpCircle,
  Link2,
  Quote,
  Reply,
  ThumbsDown,
  ThumbsUp,
  type LucideIcon,
} from "lucide-react";

export type LinkType =
  | "same-topic"
  | "supports"
  | "contradicts"
  | "references"
  | "reply-to"
  | "github-jira";

export interface LinkTypeConfig {
  icon: LucideIcon;
  colorClass: string;
  label: string;
  available: boolean;
}

export const LINK_TYPE_REGISTRY: Record<LinkType, LinkTypeConfig> = {
  "same-topic": {
    icon: GitCompare,
    colorClass: "text-on-surface-variant",
    label: "Same topic",
    available: true,
  },
  supports: {
    icon: ThumbsUp,
    colorClass: "text-secondary",
    label: "Supports",
    available: false,
  },
  contradicts: {
    icon: ThumbsDown,
    colorClass: "text-status-failed",
    label: "Contradicts",
    available: false,
  },
  references: {
    icon: Quote,
    colorClass: "text-outline",
    label: "References",
    available: false,
  },
  "reply-to": {
    icon: Reply,
    colorClass: "text-source-email",
    label: "Reply to",
    available: false,
  },
  "github-jira": {
    icon: Link2,
    colorClass: "text-source-github",
    label: "GitHub ↔ Jira",
    available: false,
  },
};

const FALLBACK: LinkTypeConfig = {
  icon: HelpCircle,
  colorClass: "text-outline",
  label: "Unknown",
  available: false,
};

export function resolveLinkType(linkType: string): LinkTypeConfig & { raw: string } {
  const known = LINK_TYPE_REGISTRY[linkType as LinkType];
  if (known) return { ...known, raw: linkType };
  return { ...FALLBACK, label: linkType, raw: linkType };
}

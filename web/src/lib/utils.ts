import { type ClassValue, clsx } from "clsx";
import { extendTailwindMerge } from "tailwind-merge";

const twMerge = extendTailwindMerge({
  extend: {
    classGroups: {
      "font-size": [
        "text-micro",
        "text-small",
        "text-caption",
        "text-body-dense",
        "text-body",
        "text-reading",
        "text-title",
        "text-heading",
        "text-label-md",
        "text-label-lg",
        "text-body-sm",
        "text-body-md",
        "text-body-lg",
        "text-headline-md",
        "text-display",
      ],
    },
  },
});

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function unescapeMarkdown(s: string): string {
  return s.replace(/\\([_*`[\]()#+\-.!])/g, "$1");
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

export function formatRelativeTime(iso: string): string {
  const date = new Date(iso);
  const now = Date.now();
  const diffMs = now - date.getTime();
  const diffMin = Math.floor(diffMs / 60_000);
  if (diffMin < 1) return "just now";
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) return `${diffHr}h ago`;
  const diffDay = Math.floor(diffHr / 24);
  if (diffDay < 7) return `${diffDay}d ago`;
  return date.toLocaleDateString();
}

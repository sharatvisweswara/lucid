import { type ClassValue, clsx } from "clsx";
import { decodeString } from "micromark-util-decode-string";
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
  // Decode escapes and character references as text; never render title HTML.
  return decodeString(s);
}

/**
 * Avoid showing the same title twice in the detail pane when normalized
 * markdown starts with a heading that matches the document title already rendered
 * in the pane header.
 */
export function stripDuplicateLeadingTitle(markdown: string, title: string | null | undefined): string {
  const trimmedTitle = title ? unescapeMarkdown(title).trim() : "";
  if (!trimmedTitle) return markdown;

  const match = markdown.match(/^ {0,3}#{1,6}[ \t]+(.+?)(?:[ \t]+#+)?[ \t]*(?:\r?\n|$)(?:\r?\n)*/);
  if (!match) return markdown;

  const heading = unescapeMarkdown(match[1] ?? "").trim();
  if (heading !== trimmedTitle) return markdown;

  return markdown.slice(match[0].length);
}

/** Extract a plain-text rendering from react-markdown heading children. */
export function nodeText(children: unknown): string {
  if (children == null) return "";
  if (typeof children === "string" || typeof children === "number") {
    return String(children);
  }
  if (Array.isArray(children)) {
    return children.map(nodeText).join("");
  }
  if (typeof children === "object" && "props" in children) {
    return nodeText((children as { props?: { children?: unknown } }).props?.children);
  }
  return "";
}

/**
 * Slugify heading text into a stable DOM id, matching the section anchors used
 * by the document detail pane. Section paths from the backend are stored as
 * ` > `-joined heading text; the last segment is the most specific anchor.
 */
export function slugify(text: string): string {
  return text
    .toLowerCase()
    .trim()
    .replace(/[^\w\s-]/g, "")
    .replace(/[\s_-]+/g, "-")
    .replace(/^-+|-+$/g, "");
}

/** Resolve a section_path (or raw heading text) to the anchor slug for lookup. */
export function sectionAnchor(sectionPath: string | null | undefined): string | null {
  if (!sectionPath) return null;
  const last = sectionPath.split(/\s+>\s+/).pop() ?? sectionPath;
  const slug = slugify(last);
  return slug || null;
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

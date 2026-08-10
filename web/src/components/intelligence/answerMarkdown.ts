import type { CitedChunk } from "@/data/types";

function markdownLinkText(value: string): string {
  return value.replace(/\\/g, "\\\\").replace(/\[/g, "\\[").replace(/\]/g, "\\]");
}

function citationLink(citation: CitedChunk): string {
  const title = citation.title.trim().replace(/\s+/g, " ") || "Untitled source";
  const summary = citation.summary.trim().replace(/\s+/g, " ");
  const link = `[${markdownLinkText(title)}](/intelligence?selected=${encodeURIComponent(citation.document_id)})`;
  return summary ? `${link} — ${summary}` : link;
}

/** Formats an Ask result for sharing: original answer Markdown followed by linked sources. */
export function formatAnswerMarkdown(answer: string, citations: CitedChunk[]): string {
  const formattedAnswer = answer.trim();
  if (citations.length === 0) return formattedAnswer;

  return `${formattedAnswer}\n\n## Sources\n\n${citations
    .map((citation, index) => `${index + 1}. ${citationLink(citation)}`)
    .join("\n")}`;
}

import type { RecentIntelligenceItem } from "@/data/types";

export function buildChatContinuationMessage(item: RecentIntelligenceItem) {
  const priorResult = item.preview.trim() || "No prior result preview is available.";
  return [
    `Continue this previous Intelligence ${item.mode} request in chat.`,
    `Original query: ${item.query}`,
    `Prior result context: ${priorResult}`,
  ].join("\n\n");
}

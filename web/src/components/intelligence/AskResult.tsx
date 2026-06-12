import { useEffect } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Icon } from "@/components/ui/icon";
import { MarkdownContent } from "@/components/shared/MarkdownContent";
import { queryKeys, useAnswer } from "@/data/hooks";
import type { CitedChunk } from "@/data/types";
import { FoundationalSources } from "./FoundationalSources";

interface AskResultProps {
  question: string;
  selectedId: string | null;
  onSelectCitation: (chunk: CitedChunk) => void;
}

export function AskResult({ question, selectedId, onSelectCitation }: AskResultProps) {
  const { data, isLoading, isError } = useAnswer(question, undefined, question.length > 0);
  const qc = useQueryClient();

  // The server records the ask session before responding, so once the answer
  // arrives the history rail is stale — refresh it.
  useEffect(() => {
    if (data) void qc.invalidateQueries({ queryKey: queryKeys.recentIntelligence });
  }, [data, qc]);

  if (isLoading) {
    return (
      <div className="flex items-center justify-center gap-2 p-8 text-on-surface-variant">
        <Icon name="progress_activity" className="text-xl animate-spin motion-reduce:animate-none" />
        Generating answer…
      </div>
    );
  }

  if (isError) {
    return <div className="p-4 text-body text-status-failed">Query failed</div>;
  }

  if (!data) return null;

  return (
    <div className="space-y-4 p-4">
      <MarkdownContent content={data.answer} className="text-body-md" />
      <FoundationalSources
        citations={data.citations}
        selectedId={selectedId}
        onSelect={onSelectCitation}
      />
    </div>
  );
}

import { MarkdownContent } from "@/components/shared/MarkdownContent";
import type { CitedChunk } from "@/data/types";
import { FoundationalSources } from "./FoundationalSources";

interface AskResultProps {
  answer: string;
  citations: CitedChunk[];
  selectedId: string | null;
  onSelectCitation: (chunk: CitedChunk) => void;
}

/** Renders a completed ask answer with its foundational sources. */
export function AskResult({ answer, citations, selectedId, onSelectCitation }: AskResultProps) {
  return (
    <div className="space-y-4 p-4">
      <MarkdownContent content={answer} className="text-body-md" />
      <FoundationalSources
        citations={citations}
        selectedId={selectedId}
        onSelect={onSelectCitation}
      />
    </div>
  );
}

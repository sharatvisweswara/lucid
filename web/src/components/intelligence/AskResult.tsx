import { useState } from "react";
import { MarkdownContent } from "@/components/shared/MarkdownContent";
import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import type { CitedChunk } from "@/data/types";
import { formatAnswerMarkdown } from "./answerMarkdown";
import { FoundationalSources } from "./FoundationalSources";

interface AskResultProps {
  answer: string;
  citations: CitedChunk[];
  selectedId: string | null;
  onSelectCitation: (chunk: CitedChunk) => void;
  /** Injectable for tests; production uses the browser clipboard. */
  writeToClipboard?: (markdown: string) => Promise<void>;
}

function browserClipboard(markdown: string): Promise<void> {
  if (!navigator.clipboard?.writeText) {
    return Promise.reject(new Error("Clipboard access is unavailable."));
  }
  return navigator.clipboard.writeText(markdown);
}

/** Renders a completed ask answer with its foundational sources. */
export function AskResult({
  answer,
  citations,
  selectedId,
  onSelectCitation,
  writeToClipboard = browserClipboard,
}: AskResultProps) {
  const [copyFeedback, setCopyFeedback] = useState<string | null>(null);
  const hasAnswer = Boolean(answer.trim());
  const copyAnswer = async () => {
    try {
      await writeToClipboard(formatAnswerMarkdown(answer, citations));
      setCopyFeedback("Copied as Markdown.");
    } catch {
      setCopyFeedback("Couldn’t copy answer. Try again.");
    }
  };

  if (!hasAnswer) {
    return <div className="p-4 text-body text-on-surface-variant">No answer was generated for this question.</div>;
  }

  return (
    <div className="space-y-4 p-4">
      <div className="flex items-center justify-end gap-2">
        {copyFeedback && (
          <span role="status" aria-live="polite" className="text-caption text-on-surface-variant">
            {copyFeedback}
          </span>
        )}
        <Button type="button" variant="ghost" size="sm" onClick={copyAnswer}>
          <Icon name="content_copy" className="text-base" />
          Copy as Markdown
        </Button>
      </div>
      <MarkdownContent content={answer} className="text-body-md" />
      <FoundationalSources
        citations={citations}
        selectedId={selectedId}
        onSelect={onSelectCitation}
      />
    </div>
  );
}

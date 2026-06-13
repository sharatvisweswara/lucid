import { Icon } from "@/components/ui/icon";
import { Button } from "@/components/ui/button";
import { MarkdownContent } from "@/components/shared/MarkdownContent";
import type { ChatMessage, CitedChunk } from "@/data/types";
import { CitationList } from "./CitationList";

interface ChatThreadProps {
  messages: ChatMessage[];
  pending: boolean;
  pendingUserMessage?: string | null;
  selectedId: string | null;
  onSelectCitation: (chunk: CitedChunk) => void;
  onRetryMessage?: (messageId: string) => void;
  retryingMessageId?: string | null;
}

export function ChatThread({
  messages,
  pending,
  pendingUserMessage,
  selectedId,
  onSelectCitation,
  onRetryMessage,
  retryingMessageId,
}: ChatThreadProps) {
  if (messages.length === 0 && !pending) {
    return (
      <div className="p-8 text-center text-body-md text-on-surface-variant">
        Start a conversation with your corpus. Replies cite the documents they draw from.
      </div>
    );
  }

  return (
    <div className="space-y-4 p-4">
      {messages.map((m) =>
        m.role === "user" ? (
          <div key={m.id} className="flex justify-end">
            <div className="max-w-[80%] rounded-2xl rounded-br-sm bg-secondary-container px-4 py-2.5 text-body-md text-on-secondary-container">
              {m.content}
            </div>
          </div>
        ) : (
            <div key={m.id} className="space-y-3">
            <div className="rounded-2xl rounded-bl-sm border border-outline-variant bg-surface-container-low p-4">
              <MarkdownContent content={m.content} className="text-body-md" />
              {m.status === "failed" && (
                <div className="mt-3 flex items-center justify-between gap-3 border-t border-outline-variant pt-3">
                  <p className="text-body-sm text-status-failed">
                    {m.error ?? "This reply failed."}
                  </p>
                  {onRetryMessage && (
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => onRetryMessage(m.id)}
                      disabled={retryingMessageId === m.id}
                    >
                      {retryingMessageId === m.id ? "Retrying…" : "Retry"}
                    </Button>
                  )}
                </div>
              )}
            </div>
            {m.citations && m.citations.length > 0 && (
              <CitationList
                citations={m.citations}
                selectedId={selectedId}
                onSelect={onSelectCitation}
              />
            )}
          </div>
        ),
      )}
      {pendingUserMessage && (
        <div className="flex justify-end">
          <div className="max-w-[80%] rounded-2xl rounded-br-sm bg-secondary-container px-4 py-2.5 text-body-md text-on-secondary-container">
            {pendingUserMessage}
          </div>
        </div>
      )}
      {pending && (
        <div className="flex items-center gap-2 px-1 text-on-surface-variant">
          <Icon name="progress_activity" className="text-base animate-spin motion-reduce:animate-none" />
          Searching corpus…
        </div>
      )}
    </div>
  );
}

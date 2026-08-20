import { Icon } from "@/components/ui/icon";
import { Button } from "@/components/ui/button";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { MarkdownContent } from "@/components/shared/MarkdownContent";
import type { ChatMessage, CitedChunk } from "@/data/types";
import { FoundationalSources } from "./FoundationalSources";
import {
  type LiveChatTurn,
  hasLiveActivity,
  summarizeLiveActivity,
} from "./chatStream";

interface ChatThreadProps {
  messages: ChatMessage[];
  pending: boolean;
  pendingUserMessage?: string | null;
  streamingTurn?: LiveChatTurn | null;
  retainedActivity?: { messageId: string; turn: LiveChatTurn } | null;
  selectedId: string | null;
  onSelectCitation: (chunk: CitedChunk) => void;
  onRetryMessage?: (messageId: string) => void;
  retryingMessageId?: string | null;
  onCancelTurn?: () => void;
  cancelling?: boolean;
}

export function ChatThread({
  messages,
  pending,
  pendingUserMessage,
  streamingTurn,
  retainedActivity,
  selectedId,
  onSelectCitation,
  onRetryMessage,
  retryingMessageId,
  onCancelTurn,
  cancelling = false,
}: ChatThreadProps) {
  if (messages.length === 0 && !pending && !streamingTurn) {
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
            {retainedActivity?.messageId === m.id &&
              (hasLiveActivity(retainedActivity.turn) ? (
                <ActivityPanel turn={retainedActivity.turn} />
              ) : (
                <CollapsedThinkingStrip />
              ))}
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
              {m.status === "cancelled" && (
                <div className="mt-3 flex items-center justify-between gap-3 border-t border-outline-variant pt-3">
                  <p className="text-body-sm text-on-surface-variant">This reply was cancelled.</p>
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
              <FoundationalSources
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
      {streamingTurn && (
        <div className="space-y-3">
          {hasLiveActivity(streamingTurn) && <ActivityPanel turn={streamingTurn} />}
          <div className="rounded-2xl rounded-bl-sm border border-outline-variant bg-surface-container-low p-4">
            {streamingTurn.assistantDraft ? (
              <MarkdownContent content={streamingTurn.assistantDraft} className="text-body-md" />
            ) : (
              <div className="flex items-center gap-2 text-on-surface-variant">
                <Icon
                  name="progress_activity"
                  className="text-base animate-spin motion-reduce:animate-none"
                />
                thinking...
              </div>
            )}
            {onCancelTurn && (
              <div className="mt-3 flex justify-end border-t border-outline-variant pt-3">
                <Button variant="outline" size="sm" onClick={onCancelTurn} disabled={cancelling}>
                  {cancelling ? "Cancelling…" : "Cancel"}
                </Button>
              </div>
            )}
          </div>
        </div>
      )}
      {pending && (
        <div className="flex items-center gap-2 px-1 text-on-surface-variant">
          <Icon name="progress_activity" className="text-base animate-spin motion-reduce:animate-none" />
          Searching corpus…
        </div>
      )}
      <div data-chat-end="" />
    </div>
  );
}

function ActivityPanel({ turn }: { turn: LiveChatTurn }) {
  return (
    <Collapsible open={!turn.activityCollapsed}>
      <div className="rounded-2xl rounded-bl-sm border border-outline-variant bg-surface-container p-3">
        <CollapsibleTrigger asChild>
          <button
            type="button"
            className="flex w-full cursor-default items-center justify-between gap-3 text-left"
          >
            <div className="flex items-center gap-2 text-body-sm text-on-surface-variant">
              <Icon name="psychology" className="text-base" />
              <span>{summarizeLiveActivity(turn)}</span>
            </div>
            <Icon
              name={turn.activityCollapsed ? "expand_more" : "expand_less"}
              className="text-base text-on-surface-variant"
            />
          </button>
        </CollapsibleTrigger>
        <CollapsibleContent className="space-y-3 pt-3">
          {turn.thinking.trim() && (
            <div className="space-y-1">
              <p className="text-label-sm uppercase tracking-[0.12em] text-on-surface-variant">
                Thinking
              </p>
              <pre className="whitespace-pre-wrap font-sans text-body-sm text-on-surface">
                {turn.thinking.trim()}
              </pre>
            </div>
          )}
          {turn.toolCalls.length > 0 && (
            <div className="space-y-2">
              <p className="text-label-sm uppercase tracking-[0.12em] text-on-surface-variant">
                Tool calls
              </p>
              <div className="space-y-2">
                {turn.toolCalls.map((toolCall, index) => (
                  <div
                    key={`${toolCall.tool_name ?? "tool"}-${index}`}
                    className="rounded-xl border border-outline-variant bg-surface-container-low px-3 py-2"
                  >
                    <div className="flex items-center justify-between gap-3 text-body-sm text-on-surface">
                      <span>{toolCall.tool_name ?? "tool"}</span>
                      <span className="text-on-surface-variant">{toolCall.status}</span>
                    </div>
                    {toolCall.returned_document_ids.length > 0 && (
                      <p className="mt-1 text-body-sm text-on-surface-variant">
                        Returned {toolCall.returned_document_ids.length} source
                        {toolCall.returned_document_ids.length === 1 ? "" : "s"}.
                      </p>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
        </CollapsibleContent>
      </div>
    </Collapsible>
  );
}

function CollapsedThinkingStrip() {
  return (
    <div className="rounded-2xl rounded-bl-sm border border-outline-variant bg-surface-container p-3">
      <div className="flex items-center gap-2 text-body-sm text-on-surface-variant">
        <Icon name="psychology" className="text-base" />
        <span>thinking...</span>
      </div>
    </div>
  );
}

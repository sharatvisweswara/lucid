import { useState } from "react";
import { useSearch } from "@tanstack/react-router";
import { AppShell } from "@/components/shell/AppShell";
import { AskResult } from "@/components/intelligence/AskResult";
import { ChatThread } from "@/components/intelligence/ChatThread";
import { SearchResults } from "@/components/intelligence/SearchResults";
import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { Input } from "@/components/ui/input";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  useChatConversation,
  useCreateChatConversation,
  useCreateSession,
  useIntelligenceSession,
  useRedoSession,
  useRetryChatMessage,
  useSendChatMessage,
} from "@/data/hooks";
import type {
  AskSessionResult,
  CitedChunk,
  IntelligenceMode,
  IntelligenceSession,
  SearchSessionResult,
} from "@/data/types";
import { usePatchSearch } from "@/lib/navigation";
import { useSelectedId, useSetSelectedId } from "@/hooks/useSelection";

type IntelligenceSearch = {
  selected?: string;
  q?: string;
  mode?: IntelligenceMode;
  session?: string;
};

const MODES: { value: IntelligenceMode; label: string; icon: string; placeholder: string }[] = [
  { value: "ask", label: "Ask", icon: "chat_bubble", placeholder: "Ask a question…" },
  { value: "search", label: "Search", icon: "search", placeholder: "Search the corpus…" },
  { value: "chat", label: "Chat", icon: "forum", placeholder: "Message your corpus…" },
];

const TITLES: Record<IntelligenceMode, string> = {
  ask: "Ask",
  search: "Search",
  chat: "Chat",
};

export function IntelligencePage() {
  const search = useSearch({ strict: false }) as IntelligenceSearch;
  const patchSearch = usePatchSearch();
  const mode: IntelligenceMode = search.mode ?? "ask";
  const activeSessionId = mode === "chat" ? null : (search.session ?? null);
  const activeConversationId = mode === "chat" ? (search.session ?? null) : null;

  const [query, setQuery] = useState("");
  const [syncedQuery, setSyncedQuery] = useState<string | null>(null);
  const [pendingChatText, setPendingChatText] = useState<string | null>(null);

  const createSession = useCreateSession();
  const redoSession = useRedoSession();
  const sessionQuery = useIntelligenceSession(activeSessionId);
  const session = sessionQuery.data;
  const conversationQuery = useChatConversation(activeConversationId);
  const createChatConversation = useCreateChatConversation();
  const sendChatMessage = useSendChatMessage(activeConversationId);
  const retryChatMessage = useRetryChatMessage(activeConversationId);
  const conversation = conversationQuery.data;

  const selectedId = useSelectedId();
  const setSelected = useSetSelectedId();

  const modeMeta = MODES.find((m) => m.value === mode)!;

  // Mirror the loaded session's query into the input so opening a history item
  // shows its query. Adjusting state during render is React's recommended
  // pattern over an effect.
  if (session && session.query !== syncedQuery) {
    setSyncedQuery(session.query);
    setQuery(session.query);
  }

  const onCitation = (chunk: CitedChunk) => {
    setSelected(chunk.document_id);
    patchSearch({ selected: chunk.document_id });
  };

  const submit = () => {
    const text = query.trim();
    if (!text) return;
    if (mode === "chat") {
      setPendingChatText(text);
      if (activeConversationId) {
        sendChatMessage.mutate(text, {
          onSettled: () => setPendingChatText(null),
        });
      } else {
        createChatConversation.mutate(text, {
          onSuccess: (created) => patchSearch({ mode: "chat", session: created.id }),
          onSettled: () => setPendingChatText(null),
        });
      }
      setQuery("");
      return;
    }
    // Find-or-create a session, then view it; the worker fills it in.
    createSession.mutate(
      { mode, query: text },
      { onSuccess: (s) => patchSearch({ mode, session: s.id }) },
    );
  };

  const switchMode = (v: string) => {
    setSyncedQuery(null);
    setQuery("");
    patchSearch({ mode: v as IntelligenceMode, session: undefined });
  };

  return (
    <AppShell title={`Intelligence — ${TITLES[mode]}`} detailMode="ask">
      <div className="flex min-h-0 flex-1 flex-col">
        <div className="space-y-3 border-b border-outline-variant p-3">
          <Tabs value={mode} onValueChange={switchMode}>
            <TabsList>
              {MODES.map((m) => (
                <TabsTrigger key={m.value} value={m.value}>
                  <Icon name={m.icon} className="mr-1.5 text-base" />
                  {m.label}
                </TabsTrigger>
              ))}
            </TabsList>
          </Tabs>
          <div className="flex gap-2">
            <Input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={modeMeta.placeholder}
              onKeyDown={(e) => e.key === "Enter" && submit()}
              className="flex-1"
            />
            <Button
              onClick={submit}
              disabled={
                createSession.isPending ||
                createChatConversation.isPending ||
                sendChatMessage.isPending ||
                retryChatMessage.isPending
              }
            >
              <Icon name={mode === "chat" ? "send" : "search"} className="text-base" />
              {mode === "chat" ? "Send" : "Go"}
            </Button>
          </div>
        </div>

        {mode === "chat" ? activeConversationId && conversationQuery.isLoading ? (
          <Working />
        ) : activeConversationId && conversationQuery.isError ? (
          <div className="p-4 text-body text-status-failed">Couldn't load this conversation.</div>
        ) : !activeConversationId && !createChatConversation.isPending ? (
          <EmptyHint mode={mode} />
        ) : (
          <ChatThread
            messages={conversation?.messages ?? []}
            pending={
              createChatConversation.isPending ||
              sendChatMessage.isPending ||
              retryChatMessage.isPending
            }
            pendingUserMessage={pendingChatText}
            selectedId={selectedId}
            onSelectCitation={onCitation}
            onRetryMessage={(messageId) => retryChatMessage.mutate(messageId)}
            retryingMessageId={retryChatMessage.variables ?? null}
          />
        ) : createSession.isPending || (activeSessionId && sessionQuery.isLoading) ? (
          <Working />
        ) : !activeSessionId ? (
          <EmptyHint mode={mode} />
        ) : sessionQuery.isError ? (
          <div className="p-4 text-body text-status-failed">Couldn't load this session.</div>
        ) : session ? (
          <SessionView
            session={session}
            selectedId={selectedId}
            onSelectCitation={onCitation}
            onSelectResult={(id) => {
              setSelected(id);
              patchSearch({ selected: id });
            }}
            onRedo={() => redoSession.mutate(session.id)}
            redoing={redoSession.isPending}
          />
        ) : null}
      </div>
    </AppShell>
  );
}

interface SessionViewProps {
  session: IntelligenceSession;
  selectedId: string | null;
  onSelectCitation: (chunk: CitedChunk) => void;
  onSelectResult: (documentId: string) => void;
  onRedo: () => void;
  redoing: boolean;
}

function SessionView({
  session,
  selectedId,
  onSelectCitation,
  onSelectResult,
  onRedo,
  redoing,
}: SessionViewProps) {
  if (session.status === "pending" || session.status === "processing") {
    return <Working />;
  }

  if (session.status === "failed") {
    return (
      <div className="space-y-4 p-8 text-center">
        <p className="text-body-md text-status-failed">{session.error ?? "This session failed."}</p>
        <Button onClick={onRedo} disabled={redoing} variant="outline">
          <Icon name="refresh" className="text-base" />
          {redoing ? "Retrying…" : "Retry"}
        </Button>
      </div>
    );
  }

  let content;
  if (session.mode === "ask") {
    const result = session.result as AskSessionResult | null;
    content = (
      <AskResult
        answer={result?.answer ?? ""}
        citations={result?.citations ?? []}
        selectedId={selectedId}
        onSelectCitation={onSelectCitation}
      />
    );
  } else {
    const result = session.result as SearchSessionResult | null;
    content = (
      <SearchResults
        query={session.query}
        results={result?.results ?? []}
        selectedId={selectedId}
        onSelect={onSelectResult}
      />
    );
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex justify-end px-4 pt-3">
        <Button variant="ghost" size="sm" onClick={onRedo} disabled={redoing}>
          <Icon name="refresh" className="text-base" />
          {redoing ? "Redoing…" : "Redo"}
        </Button>
      </div>
      <div className="min-h-0 flex-1 overflow-auto">{content}</div>
    </div>
  );
}

function Working() {
  return (
    <div className="flex items-center justify-center gap-2 p-8 text-on-surface-variant">
      <Icon name="progress_activity" className="text-xl animate-spin motion-reduce:animate-none" />
      Working…
    </div>
  );
}

function EmptyHint({ mode }: { mode: IntelligenceMode }) {
  const text =
    mode === "ask"
      ? "Ask a question to get a synthesized, source-backed answer."
      : mode === "search"
        ? "Search the corpus for matching documents."
        : "Start a conversation with your corpus. Replies persist and cite the documents they use.";
  return <div className="p-8 text-center text-body-md text-on-surface-variant">{text}</div>;
}

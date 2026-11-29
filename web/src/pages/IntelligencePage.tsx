import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSearch } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";
import { ChatModelPicker } from "@/components/intelligence/ChatModelPicker";
import { dataClient } from "@/data";
import { AppShell } from "@/components/shell/AppShell";
import { AskResult } from "@/components/intelligence/AskResult";
import { ChatThread } from "@/components/intelligence/ChatThread";
import {
  applyChatStreamEvent,
  createLiveChatTurn,
  type LiveChatTurn,
} from "@/components/intelligence/chatStream";
import { SearchResults } from "@/components/intelligence/SearchResults";
import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { Input } from "@/components/ui/input";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  useChatConversation,
  useCancelChatTurn,
  useCreateSession,
  useIntelligenceSession,
  useRedoSession,
  useResumeChatTurn,
  useRetryChatMessage,
  useRetryChatTurn,
  useStreamChatMessage,
  useStreams,
} from "@/data/hooks";
import type {
  AskSessionResult,
  CitedChunk,
  ChatMessage,
  IntelligenceMode,
  IntelligenceSession,
  SearchResult,
  SearchSessionResult,
  QueryScope,
} from "@/data/types";
import { usePatchSearch } from "@/lib/navigation";
import { useSelectedId, useSetSelectedId } from "@/hooks/useSelection";
import { requestCitationJump } from "@/hooks/useCitationJump";

type IntelligenceSearch = QueryScope & {
  selected?: string;
  q?: string;
  mode?: IntelligenceMode;
  session?: string;
  entity_name?: string;
};

const SCOPE_KEYS: (keyof QueryScope)[] = [
  "source_type",
  "category",
  "status",
  "entity",
  "from",
  "to",
  "stream_id",
  "stream_kind",
  "origin",
];

function queryScope(search: IntelligenceSearch): QueryScope | undefined {
  const scope = Object.fromEntries(
    SCOPE_KEYS.flatMap((key) => (search[key] ? [[key, search[key]]] : [])),
  ) as QueryScope;
  return Object.keys(scope).length ? scope : undefined;
}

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
  const routeQuery = search.q ?? "";
  const [profileChoice, setProfileChoice] = useState("");
  const modelApi = dataClient.modelSettings;
  const newModelPicker = mode === "chat" && !activeConversationId && !!modelApi;
  const modelQuery = useQuery({
    queryKey: ["model-settings"], queryFn: () => modelApi!.read(), enabled: newModelPicker,
    retry: false, staleTime: 30000,
  });
  const legacyModelApi = (modelQuery.error as { status?: number } | null)?.status === 404;
  const chatStep = modelQuery.data?.steps.find((step) => step.id === "chat");
  const startProfile = profileChoice || chatStep?.effective_profile_id;
  const modelUnavailable = newModelPicker && !legacyModelApi && (
    modelQuery.isError || !startProfile || !chatStep?.eligible_profile_ids.includes(startProfile) ||
    !modelQuery.data?.profiles.some((p) => p.id === startProfile && p.available)
  );

  const [query, setQuery] = useState(routeQuery);
  const [syncedQuery, setSyncedQuery] = useState<string | null>(null);
  const [syncedRouteQuery, setSyncedRouteQuery] = useState(routeQuery);
  const [pendingChatText, setPendingChatText] = useState<string | null>(null);
  const [liveChatTurn, setLiveChatTurn] = useState<LiveChatTurn | null>(null);
  const [completedAssistantTurn, setCompletedAssistantTurn] = useState<{
    conversationId: string;
    message: ChatMessage;
    turn: LiveChatTurn;
  } | null>(null);
  const [resumeCursor, setResumeCursor] = useState({ turnId: null as string | null, sequence: 0 });
  const liveChatTurnRef = useRef<LiveChatTurn | null>(null);
  const chatScrollRef = useRef<HTMLDivElement | null>(null);

  const createSession = useCreateSession();
  const redoSession = useRedoSession();
  const sessionQuery = useIntelligenceSession(activeSessionId);
  const session = sessionQuery.data;
  const { data: streams = [] } = useStreams();
  const requestedScope = useMemo(() => queryScope(search), [search]);
  const activeScope = session?.scope ?? requestedScope;
  const conversationQuery = useChatConversation(activeConversationId);
  const streamChatMessage = useStreamChatMessage();
  const resumeChatTurn = useResumeChatTurn();
  const cancelChatTurn = useCancelChatTurn();
  const retryChatMessage = useRetryChatMessage(activeConversationId);
  const retryChatTurn = useRetryChatTurn();
  const conversation = conversationQuery.data;
  const activeTurn = conversation?.active_turn ?? null;
  const activeTurnId = activeTurn?.id ?? null;
  const resumeChatTurnMutation = resumeChatTurn.mutate;
  if (resumeCursor.turnId !== activeTurnId) {
    setResumeCursor({
      turnId: activeTurnId,
      sequence: activeTurn?.event_sequence ?? 0,
    });
  }

  const selectedId = useSelectedId();
  const setSelected = useSetSelectedId();

  const modeMeta = MODES.find((m) => m.value === mode)!;
  const conversationMessages =
    conversation?.messages.filter(
      (message) => message.status !== "pending" && message.status !== "processing",
    ) ?? [];
  const displayedLiveTurn =
    liveChatTurn ??
    (activeTurn
      ? { ...createLiveChatTurn(), assistantDraft: activeTurn.assistant_draft }
      : null);
  const retainedActivity =
    completedAssistantTurn &&
    (!activeConversationId || completedAssistantTurn.conversationId === activeConversationId)
      ? {
          messageId: completedAssistantTurn.message.id,
          turn: completedAssistantTurn.turn,
        }
      : null;
  const visibleChatMessages =
    retainedActivity &&
    completedAssistantTurn &&
    !conversationMessages.some((message) => message.id === retainedActivity.messageId)
      ? [...conversationMessages, completedAssistantTurn.message]
      : conversationMessages;
  const scrollChatToBottom = () => {
    const node = chatScrollRef.current;
    if (!node) return;
    window.requestAnimationFrame(() => {
      window.requestAnimationFrame(() => {
        const currentNode = chatScrollRef.current;
        if (!currentNode) return;
        currentNode.scrollTo(0, currentNode.scrollHeight);
        currentNode
          .querySelector("[data-chat-end]")
          ?.scrollIntoView({ block: "end" });
      });
    });
  };

  // Mirror the loaded session's query into the input so opening a history item
  // shows its query. Adjusting state during render is React's recommended
  // pattern over an effect.
  if (session && session.query !== syncedQuery) {
    setSyncedQuery(session.query);
    setQuery(session.query);
  }
  if (!session && routeQuery !== syncedRouteQuery) {
    setSyncedRouteQuery(routeQuery);
    setQuery(routeQuery);
  }

  // Drop a stale completed turn when leaving chat mode or switching conversations.
  // Adjusting state during render (the same pattern used for syncedQuery above)
  // rather than in an effect.
  const [syncedChatScope, setSyncedChatScope] = useState({ mode, activeConversationId });
  if (syncedChatScope.mode !== mode || syncedChatScope.activeConversationId !== activeConversationId) {
    setSyncedChatScope({ mode, activeConversationId });
    if (mode !== "chat") {
      setCompletedAssistantTurn(null);
    } else if (!liveChatTurn && activeConversationId) {
      setCompletedAssistantTurn((current) =>
        current && current.conversationId !== activeConversationId ? null : current,
      );
    }
  }

  useEffect(() => {
    if (mode !== "chat") return;
    scrollChatToBottom();
  }, [
    mode,
    visibleChatMessages.length,
    pendingChatText,
    displayedLiveTurn?.assistantDraft,
    displayedLiveTurn?.thinking,
    displayedLiveTurn?.toolCalls.length,
    retainedActivity?.messageId,
    retryChatMessage.isPending,
    retryChatTurn.isPending,
  ]);

  const handleChatEvent = useCallback(
    (event: Parameters<typeof applyChatStreamEvent>[1]) => {
      if (event.event === "message_started") {
        setPendingChatText(null);
        if (!activeConversationId) {
          patchSearch({ mode: "chat", session: event.data.conversation.id });
        }
        scrollChatToBottom();
        return;
      }
      if (
        event.event === "message_completed" ||
        event.event === "message_failed" ||
        event.event === "message_cancelled"
      ) {
        setPendingChatText(null);
        const finishedTurn = liveChatTurnRef.current;
        if (finishedTurn && event.data.assistant_message) {
          setCompletedAssistantTurn({
            conversationId: event.data.conversation.id,
            message: event.data.assistant_message,
            turn: finishedTurn,
          });
        }
        liveChatTurnRef.current = null;
        setLiveChatTurn(null);
        scrollChatToBottom();
        return;
      }
      setLiveChatTurn((current) => {
        const next = applyChatStreamEvent(current ?? createLiveChatTurn(), event);
        liveChatTurnRef.current = next;
        return next;
      });
      scrollChatToBottom();
    },
    [activeConversationId, patchSearch],
  );

  useEffect(() => {
    if (!activeTurnId || streamChatMessage.isPending) return;
    const controller = new AbortController();
    const recoveredTurn = createLiveChatTurn();
    liveChatTurnRef.current = recoveredTurn;
    resumeChatTurnMutation(
      {
        turnId: activeTurnId,
        afterSequence: resumeCursor.sequence,
        onEvent: handleChatEvent,
        signal: controller.signal,
      },
      {
        onError: (error) => {
          if (controller.signal.aborted || (error as Error).name === "AbortError") return;
          liveChatTurnRef.current = null;
          setLiveChatTurn(null);
        },
      },
    );
    return () => controller.abort();
  }, [
    activeTurnId,
    handleChatEvent,
    resumeChatTurnMutation,
    resumeCursor.sequence,
    streamChatMessage.isPending,
  ]);

  const onCitation = (chunk: CitedChunk) => {
    requestCitationJump(chunk);
    setSelected(chunk.document_id);
    patchSearch({ selected: chunk.document_id });
  };

  const startNewChat = () => {
    setProfileChoice("");
    streamChatMessage.reset();
    setQuery("");
    setPendingChatText(null);
    setLiveChatTurn(null);
    liveChatTurnRef.current = null;
    setCompletedAssistantTurn(null);
    setSelected(null);
    patchSearch({ mode: "chat", session: undefined, selected: undefined, q: undefined });
  };

  const submit = () => {
    const text = query.trim();
    if (!text || modelUnavailable) return;
    if (mode === "chat") {
      if (streamChatMessage.isPending || activeTurn || retryChatTurn.isPending || retryChatMessage.isPending) return;
      setPendingChatText(text);
      scrollChatToBottom();
      const nextLiveTurn = createLiveChatTurn();
      liveChatTurnRef.current = nextLiveTurn;
      setLiveChatTurn(nextLiveTurn);
      setCompletedAssistantTurn(null);
      streamChatMessage.mutate(
        {
          conversationId: activeConversationId,
          profileId: !activeConversationId && !legacyModelApi ? profileChoice || undefined : undefined,
          message: text,
          onEvent: handleChatEvent,
        },
        {
          onError: () => {
            setQuery((draft) => draft || text);
            setPendingChatText(null);
            liveChatTurnRef.current = null;
            setLiveChatTurn(null);
            setCompletedAssistantTurn(null);
            scrollChatToBottom();
          },
        },
      );
      setQuery("");
      return;
    }
    // Find-or-create a session, then view it; the worker fills it in.
    createSession.mutate(
      { mode, query: text, scope: requestedScope },
      { onSuccess: (s) => patchSearch({ mode, session: s.id }) },
    );
  };

  const switchMode = (v: string) => {
    setSyncedQuery(null);
    setQuery("");
    patchSearch({ mode: v as IntelligenceMode, session: undefined });
  };

  const composer = (
    <div className="space-y-2">
      {newModelPicker && !legacyModelApi && <ChatModelPicker settings={modelQuery.data} choice={profileChoice} onChange={setProfileChoice}
        loading={modelQuery.isPending} failed={modelQuery.isError} refresh={() => void modelQuery.refetch()} />}
      {mode === "chat" && activeConversationId && conversation?.model_label && <p className="text-caption text-muted-foreground">Conversation model · {conversation.model_label}</p>}
      {mode === "chat" && streamChatMessage.isError && <p role="alert" className="text-caption text-status-failed">{streamChatMessage.error.message || "Could not send this message."}</p>}
      {mode !== "chat" && activeScope && (
        <ScopeIndicator
          scope={activeScope}
          entityName={search.entity_name}
          streamName={streams.find((stream) => stream.id === activeScope.stream_id)?.title}
          onClear={() =>
            patchSearch({
              source_type: undefined,
              status: undefined,
              entity: undefined,
              from: undefined,
              to: undefined,
              stream_id: undefined,
              stream_kind: undefined,
              origin: undefined,
              entity_name: undefined,
              session: undefined,
            })
          }
        />
      )}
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
            modelUnavailable ||
            createSession.isPending ||
            streamChatMessage.isPending ||
            retryChatMessage.isPending ||
            retryChatTurn.isPending ||
            !!activeTurn
          }
        >
          <Icon name={mode === "chat" ? "send" : "search"} className="text-base" />
          {mode === "chat" ? "Send" : "Go"}
        </Button>
      </div>
    </div>
  );

  return (
    <AppShell title={`Intelligence — ${TITLES[mode]}`} detailMode="ask">
      <div className="flex min-h-0 flex-1 flex-col">
        <div className="flex items-center justify-between gap-3 border-b border-outline-variant p-3">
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
          {mode === "chat" && (
            <Button variant="outline" size="sm" onClick={startNewChat}>
              <Icon name="add_comment" className="text-base" />
              New chat
            </Button>
          )}
        </div>

        {mode === "chat" ? (
          <>
            <div className="min-h-0 flex-1">
              <div ref={chatScrollRef} className="h-full overflow-auto">
                {activeConversationId &&
                conversationQuery.isLoading &&
                !streamChatMessage.isPending &&
                !liveChatTurn ? (
                  <Working />
                ) : activeConversationId && conversationQuery.isError ? (
                  <div className="p-4 text-body text-status-failed">
                    Couldn't load this conversation.
                  </div>
                ) : !activeConversationId && !streamChatMessage.isPending ? (
                  <EmptyHint mode={mode} />
                ) : (
                  <ChatThread
                    messages={visibleChatMessages}
                    pending={retryChatMessage.isPending && !liveChatTurn}
                    pendingUserMessage={pendingChatText}
                    streamingTurn={displayedLiveTurn}
                    retainedActivity={retainedActivity}
                    selectedId={selectedId}
                    onSelectCitation={onCitation}
                    onRetryMessage={(messageId) => {
                      const turnId = conversationMessages.find(
                        (message) => message.id === messageId,
                      )?.turn_id;
                      if (turnId) retryChatTurn.mutate(turnId);
                      else retryChatMessage.mutate(messageId);
                    }}
                    retryingMessageId={
                      retryChatTurn.isPending && retryChatTurn.variables
                        ? (conversationMessages.find(
                            (message) => message.turn_id === retryChatTurn.variables,
                          )?.id ?? null)
                        : retryChatMessage.isPending
                          ? (retryChatMessage.variables ?? null)
                          : null
                    }
                    onCancelTurn={
                      activeTurn ? () => cancelChatTurn.mutate(activeTurn.id) : undefined
                    }
                    cancelling={
                      cancelChatTurn.isPending || activeTurn?.status === "cancel_requested"
                    }
                  />
                )}
              </div>
            </div>
            <div className="border-t border-outline-variant p-3">
              {composer}
            </div>
          </>
        ) : (
          <>
            <div className="border-b border-outline-variant p-3">
              {composer}
            </div>
            {createSession.isPending || (activeSessionId && sessionQuery.isLoading) ? (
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
          </>
        )}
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
  const [searchResult, setSearchResult] = useState<SearchSessionResult | null>(null);
  const [extraResults, setExtraResults] = useState<SearchResult[]>([]);
  const [loadingMore, setLoadingMore] = useState(false);
  const [loadMoreError, setLoadMoreError] = useState<string | null>(null);

  /* eslint-disable react-hooks/set-state-in-effect -- reset local pagination for a new session */
  useEffect(() => {
    // This synchronizes locally paginated results when the persisted session changes.
    if (session.mode === "search" && session.status === "ready") {
      setSearchResult((session.result as SearchSessionResult | null) ?? null);
    } else {
      setSearchResult(null);
    }
    setExtraResults([]);
    setLoadingMore(false);
    setLoadMoreError(null);
  }, [session.id, session.mode, session.result, session.status, session.updated_at]);
  /* eslint-enable react-hooks/set-state-in-effect */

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
    const result = searchResult ?? (session.result as SearchSessionResult | null);
    const visibleResults = [...(result?.results ?? []), ...extraResults];
    const loadMore = async () => {
      if (!result || loadingMore || visibleResults.length >= result.total_count) return;
      setLoadingMore(true);
      setLoadMoreError(null);
      try {
        const nextPage = await dataClient.search(
          session.query,
          result.limit,
          visibleResults.length,
          session.scope,
        );
        setExtraResults((current) => [...current, ...nextPage.results]);
        setSearchResult((current) =>
          current
            ? {
                ...current,
                total_count: nextPage.total_count,
                search_latency_ms: nextPage.search_latency_ms,
              }
            : nextPage,
        );
      } catch (error) {
        setLoadMoreError(error instanceof Error ? error.message : "Couldn't load more results.");
      } finally {
        setLoadingMore(false);
      }
    };
    content = (
      <SearchResults
        query={session.query}
        results={visibleResults}
        totalCount={result?.total_count ?? 0}
        searchLatencyMs={result?.search_latency_ms ?? 0}
        pageSize={result?.limit ?? 10}
        selectedId={selectedId}
        onSelect={onSelectResult}
        onLoadMore={loadMore}
        loadingMore={loadingMore}
        loadMoreError={loadMoreError}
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

function ScopeIndicator({
  scope,
  entityName,
  streamName,
  onClear,
}: {
  scope: QueryScope;
  entityName?: string;
  streamName?: string | null;
  onClear: () => void;
}) {
  const labels = [
    scope.stream_id && `Stream: ${streamName ?? scope.stream_id}`,
    scope.entity && `Entity: ${entityName ?? `#${scope.entity}`}`,
    scope.source_type && `Type: ${scope.source_type}`,
    scope.category && `Category: ${scope.category}`,
    scope.status && `Status: ${scope.status}`,
    scope.stream_kind && `Kind: ${scope.stream_kind}`,
    scope.origin && `Origin: ${scope.origin}`,
    scope.from && `From: ${new Date(scope.from).toLocaleDateString()}`,
    scope.to && `To: ${new Date(scope.to).toLocaleDateString()}`,
  ].filter(Boolean);
  return (
    <div className="flex items-center gap-2 text-caption text-on-surface-variant" aria-label="Active query scope">
      <Icon name="filter_alt" className="text-base text-secondary" />
      <span>Scoped to {labels.join(" · ")}</span>
      <Button variant="ghost" size="sm" className="h-6 px-1" onClick={onClear}>
        Clear scope
      </Button>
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

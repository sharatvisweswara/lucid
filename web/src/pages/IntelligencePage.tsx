import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useSearch } from "@tanstack/react-router";
import { AppShell } from "@/components/shell/AppShell";
import { AskResult } from "@/components/intelligence/AskResult";
import { ChatThread } from "@/components/intelligence/ChatThread";
import { SearchResults } from "@/components/intelligence/SearchResults";
import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { Input } from "@/components/ui/input";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { queryKeys, useChat, useRecentIntelligence } from "@/data/hooks";
import type { ChatMessage, CitedChunk, IntelligenceMode } from "@/data/types";
import { usePatchSearch } from "@/lib/navigation";
import { useSelectedId, useSetSelectedId } from "@/hooks/useSelection";

type IntelligenceSearch = {
  selected?: string;
  q?: string;
  mode?: IntelligenceMode;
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
  const submitted = search.q ?? "";

  const [query, setQuery] = useState(submitted);
  const [prevSubmitted, setPrevSubmitted] = useState(submitted);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const chat = useChat();
  const idRef = useRef(0);
  const seededRef = useRef<string | null>(null);

  const qc = useQueryClient();
  const { data: recentItems = [], isLoading: recentsLoading } = useRecentIntelligence();
  const selectedId = useSelectedId();
  const setSelected = useSetSelectedId();

  const modeMeta = MODES.find((m) => m.value === mode)!;

  // Mirror the active query into the input when it changes via the URL
  // (e.g. a Recent Intelligence item is opened from the rail). Adjusting
  // state during render is React's recommended pattern over an effect.
  if (mode !== "chat" && submitted !== prevSubmitted) {
    setPrevSubmitted(submitted);
    setQuery(submitted);
  }

  const sendChat = (text: string, base: ChatMessage[]) => {
    const userMsg: ChatMessage = {
      id: `user-${idRef.current++}`,
      role: "user",
      content: text,
    };
    const next = [...base, userMsg];
    setMessages(next);
    chat.mutate(
      { messages: next },
      {
        onSuccess: (res) => {
          setMessages((prev) => [...prev, { ...res.message, id: `assistant-${idRef.current++}` }]);
          void qc.invalidateQueries({ queryKey: queryKeys.recentIntelligence });
        },
      },
    );
  };

  // Handle a chat query arriving via the URL (e.g. opening a Recent item).
  // If a recorded session matches, restore that exchange instead of re-running
  // the model; otherwise seed a fresh thread. Wait for the history cache to
  // load first so a restorable session isn't missed and re-queried.
  useEffect(() => {
    if (mode !== "chat" || !submitted || seededRef.current === submitted) return;
    if (recentsLoading) return;
    seededRef.current = submitted;
    const restorable = recentItems.find(
      (it) => it.mode === "chat" && it.query === submitted && it.result,
    );
    if (restorable?.result) {
      setMessages([
        { id: `user-${idRef.current++}`, role: "user", content: submitted },
        {
          id: `assistant-${idRef.current++}`,
          role: "assistant",
          content: restorable.result.content,
          citations: restorable.result.citations,
        },
      ]);
      return;
    }
    setMessages([]);
    sendChat(submitted, []);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode, submitted, recentsLoading, recentItems]);

  const onCitation = (chunk: CitedChunk) => {
    setSelected(chunk.document_id);
    patchSearch({ selected: chunk.document_id });
  };

  const submit = () => {
    const text = query.trim();
    if (!text) return;
    if (mode === "chat") {
      sendChat(text, messages);
      setQuery("");
    } else {
      // The ask/search session is recorded server-side before the response
      // returns; AskResult / SearchResults invalidate the history rail once
      // their query settles, so no timer is needed here.
      patchSearch({ q: text });
    }
  };

  return (
    <AppShell title={`Intelligence — ${TITLES[mode]}`} detailMode="ask">
      <div className="flex min-h-0 flex-1 flex-col">
          <div className="space-y-3 border-b border-outline-variant p-3">
            <Tabs value={mode} onValueChange={(v) => patchSearch({ mode: v })}>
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
              <Button onClick={submit}>
                <Icon name={mode === "chat" ? "send" : "search"} className="text-base" />
                {mode === "chat" ? "Send" : "Go"}
              </Button>
            </div>
          </div>

          {mode === "ask" &&
            (submitted ? (
              <AskResult question={submitted} selectedId={selectedId} onSelectCitation={onCitation} />
            ) : (
              <EmptyHint mode="ask" />
            ))}

          {mode === "search" &&
            (submitted ? (
              <SearchResults query={submitted} selectedId={selectedId} onSelect={(id) => {
                setSelected(id);
                patchSearch({ selected: id });
              }} />
            ) : (
              <EmptyHint mode="search" />
            ))}

          {mode === "chat" && (
            <ChatThread
              messages={messages}
              pending={chat.isPending}
              selectedId={selectedId}
              onSelectCitation={onCitation}
            />
          )}
      </div>
    </AppShell>
  );
}

function EmptyHint({ mode }: { mode: IntelligenceMode }) {
  const text =
    mode === "ask"
      ? "Ask a question to get a synthesized, source-backed answer."
      : "Search the corpus for matching documents.";
  return <div className="p-8 text-center text-body-md text-on-surface-variant">{text}</div>;
}

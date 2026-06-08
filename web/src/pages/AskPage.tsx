import { useSearch } from "@tanstack/react-router";
import { usePatchSearch } from "@/lib/navigation";
import { Loader2, Search } from "lucide-react";
import { useState } from "react";
import { AppShell } from "@/components/shell/AppShell";
import { MarkdownContent } from "@/components/shared/MarkdownContent";
import { SourceIcon } from "@/components/shared/SourceIcon";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useAnswer, useSearch as useSearchQuery } from "@/data/hooks";
import { useSelectedId, useSetSelectedId } from "@/hooks/useSelection";
import { cn } from "@/lib/utils";

type AskSearch = {
  selected?: string;
  mode?: "answer" | "results";
  q?: string;
  chunk?: string;
};

const RECENT = ["How does hybrid retrieval work?", "What is Hermione built on?"];

export function AskPage() {
  const search = useSearch({ strict: false }) as AskSearch;
  const patchSearch = usePatchSearch();
  const mode = search.mode ?? "answer";
  const [query, setQuery] = useState(search.q ?? "");
  const [submitted, setSubmitted] = useState(search.q ?? "");
  const selectedId = useSelectedId();
  const setSelected = useSetSelectedId();
  const scrollChunk = search.chunk ? Number(search.chunk) : null;

  const searchQ = useSearchQuery(submitted, undefined, mode === "results" && submitted.length > 0);
  const answerQ = useAnswer(submitted, undefined, mode === "answer" && submitted.length > 0);

  const submit = () => {
    setSubmitted(query);
    patchSearch({ q: query });
  };

  const setMode = (value: string) => {
    patchSearch({ mode: value });
  };

  const isLoading = mode === "answer" ? answerQ.isLoading : searchQ.isLoading;
  const isError = mode === "answer" ? answerQ.isError : searchQ.isError;

  return (
    <AppShell
      title={submitted ? `Ask — "${submitted}"` : "Ask"}
      detailMode="ask"
      scrollToChunkId={scrollChunk}
    >
      <div className="space-y-3 border-b border-border p-3">
        <div className="flex gap-2">
          <Input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Ask a question or search the corpus…"
            onKeyDown={(e) => e.key === "Enter" && submit()}
            className="flex-1"
          />
          <Button onClick={submit}>
            <Search className="h-4 w-4" />
            Go
          </Button>
        </div>
        <Tabs value={mode} onValueChange={setMode}>
          <TabsList>
            <TabsTrigger value="answer">Answer</TabsTrigger>
            <TabsTrigger value="results">Results</TabsTrigger>
          </TabsList>
        </Tabs>
      </div>

      {!submitted && (
        <div className="p-4">
          <p className="mb-2 text-small text-muted-foreground">Recent queries</p>
          <ul className="space-y-1">
            {RECENT.map((q) => (
              <li key={q}>
                <button
                  type="button"
                  className="text-body text-accent hover:underline"
                  onClick={() => {
                    setQuery(q);
                    setSubmitted(q);
                  }}
                >
                  {q}
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}

      {submitted && isLoading && (
        <div className="flex items-center justify-center gap-2 p-8 text-muted-foreground">
          <Loader2 className="h-5 w-5 animate-spin motion-reduce:animate-none" />
          {mode === "answer" ? "Generating answer…" : "Searching…"}
        </div>
      )}

      {submitted && isError && (
        <div className="p-4 text-status-failed text-body">Query failed</div>
      )}

      {submitted && mode === "answer" && answerQ.data && !isLoading && (
        <div className="space-y-4 p-4">
          <MarkdownContent content={answerQ.data.answer} className="text-body" />
          {answerQ.data.citations.length > 0 && (
            <section>
              <h3 className="mb-2 text-small font-medium text-muted-foreground">Citations</h3>
              <ul className="space-y-2">
                {answerQ.data.citations.map((c, i) => (
                  <li key={c.chunk_id}>
                    <button
                      type="button"
                      className={cn(
                        "w-full rounded-md border border-border p-2 text-left hover:bg-muted/50",
                        selectedId === c.document_id && "bg-muted/70",
                      )}
                      onClick={() => {
                        setSelected(c.document_id);
                        patchSearch({
                          selected: c.document_id,
                          chunk: String(c.chunk_id),
                        });
                      }}
                    >
                      <span className="text-micro font-medium text-accent">[{i + 1}]</span>{" "}
                      <span className="text-body-dense font-medium">{c.title}</span>
                      <p className="mt-0.5 line-clamp-2 text-small text-muted-foreground">
                        {c.snippet}
                      </p>
                      {(c.section_path || c.page) && (
                        <p className="text-micro text-muted-foreground">
                          {c.section_path}
                          {c.page ? ` · p.${c.page}` : ""}
                        </p>
                      )}
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
      )}

      {submitted && mode === "results" && searchQ.data && !isLoading && (
        <div className="min-h-0 flex-1 overflow-auto">
          {searchQ.data.length === 0 ? (
            <p className="p-8 text-center text-body text-muted-foreground">No results</p>
          ) : (
            <ul>
              {searchQ.data.map((r) => (
                <li key={r.document_id}>
                  <button
                    type="button"
                    className={cn(
                      "flex w-full items-start gap-2 border-b border-border px-3 py-3 text-left hover:bg-muted/40",
                      selectedId === r.document_id && "bg-muted/70",
                    )}
                    onClick={() => setSelected(r.document_id)}
                  >
                    <SourceIcon sourceName={r.source_name} />
                    <div className="min-w-0 flex-1">
                      <div className="flex justify-between gap-2">
                        <p className="truncate text-body-dense font-medium">{r.title}</p>
                        <span className="shrink-0 text-micro text-muted-foreground">
                          {(r.score * 100).toFixed(0)}%
                        </span>
                      </div>
                      <p className="mt-0.5 line-clamp-2 text-small text-muted-foreground">
                        {r.best_chunk}
                      </p>
                    </div>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </AppShell>
  );
}

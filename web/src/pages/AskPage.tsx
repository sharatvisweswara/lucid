import { useSearch } from "@tanstack/react-router";
import { usePatchSearch } from "@/lib/navigation";
import { Icon } from "@/components/ui/icon";
import { useState } from "react";
import { AppShell } from "@/components/shell/AppShell";
import { MarkdownContent } from "@/components/shared/MarkdownContent";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useAnswer } from "@/data/hooks";
import { useSelectedId, useSetSelectedId } from "@/hooks/useSelection";
import { cn } from "@/lib/utils";

type AskSearch = {
  selected?: string;
  q?: string;
  chunk?: string;
};

const RECENT = ["How does hybrid retrieval work?", "What is Hermione built on?"];

export function AskPage() {
  const search = useSearch({ strict: false }) as AskSearch;
  const patchSearch = usePatchSearch();
  const [query, setQuery] = useState(search.q ?? "");
  const [submitted, setSubmitted] = useState(search.q ?? "");
  const selectedId = useSelectedId();
  const setSelected = useSetSelectedId();
  const scrollChunk = search.chunk ? Number(search.chunk) : null;

  const answerQ = useAnswer(submitted, undefined, submitted.length > 0);

  const submit = () => {
    setSubmitted(query);
    patchSearch({ q: query });
  };

  return (
    <AppShell
      title={submitted ? `Ask — "${submitted}"` : "Ask"}
      detailMode="ask"
      scrollToChunkId={scrollChunk}
      layout="standard"
    >
      <div className="border-b border-border p-3">
        <div className="flex gap-2">
          <Input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Ask a question…"
            onKeyDown={(e) => e.key === "Enter" && submit()}
            className="flex-1"
          />
          <Button onClick={submit}>
            <Icon name="search" className="text-base" />
            Go
          </Button>
        </div>
      </div>

      {!submitted && (
        <div className="p-4">
          <p className="mb-2 text-body-sm text-muted-foreground">Recent queries</p>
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

      {submitted && answerQ.isLoading && (
        <div className="flex items-center justify-center gap-2 p-8 text-muted-foreground">
          <Icon name="progress_activity" className="text-xl animate-spin motion-reduce:animate-none" />
          Generating answer…
        </div>
      )}

      {submitted && answerQ.isError && (
        <div className="p-4 text-status-failed text-body">Query failed</div>
      )}

      {submitted && answerQ.data && !answerQ.isLoading && (
        <div className="space-y-4 p-4">
          <MarkdownContent content={answerQ.data.answer} className="text-body-md" />
          {answerQ.data.citations.length > 0 && (
            <section className="rounded-md border border-border">
              <h3 className="px-3 pt-3 pb-2 text-body font-medium text-muted-foreground">
                Sources
              </h3>
              <ul>
                {answerQ.data.citations.map((c, i) => (
                  <li key={c.chunk_id} className="border-t border-border">
                    <button
                      type="button"
                      className={cn(
                        "w-full px-3 py-2.5 text-left hover:bg-muted/50",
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
                      <div className="flex items-baseline gap-1.5">
                        <span className="text-body-sm font-medium text-accent">[{i + 1}]</span>
                        <span className="text-body font-medium">{c.title}</span>
                        {(c.section_path || c.page) && (
                          <span className="text-body-sm text-muted-foreground">
                            {c.section_path}
                            {c.page ? ` · p.${c.page}` : ""}
                          </span>
                        )}
                      </div>
                      <p className="mt-0.5 line-clamp-2 text-body-sm text-muted-foreground">
                        {c.snippet}
                      </p>
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
      )}
    </AppShell>
  );
}

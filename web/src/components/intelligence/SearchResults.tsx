import { useEffect } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Icon } from "@/components/ui/icon";
import { SourceIcon } from "@/components/shared/SourceIcon";
import { queryKeys, useSearch } from "@/data/hooks";
import { cn } from "@/lib/utils";

interface SearchResultsProps {
  query: string;
  selectedId: string | null;
  onSelect: (documentId: string) => void;
}

/** Splits text around case-insensitive matches of `term`, marking the hits. */
function highlight(text: string, term: string) {
  const trimmed = term.trim();
  if (!trimmed) return text;
  const escaped = trimmed.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const parts = text.split(new RegExp(`(${escaped})`, "ig"));
  return parts.map((part, i) =>
    part.toLowerCase() === trimmed.toLowerCase() ? (
      <mark key={i} className="rounded bg-primary/20 px-0.5 text-primary">
        {part}
      </mark>
    ) : (
      part
    ),
  );
}

export function SearchResults({ query, selectedId, onSelect }: SearchResultsProps) {
  const { data: results, isLoading, isError } = useSearch(query, undefined, query.length > 0);
  const qc = useQueryClient();

  // The server records the search session before responding, so once results
  // arrive the history rail is stale — refresh it.
  useEffect(() => {
    if (results) void qc.invalidateQueries({ queryKey: queryKeys.recentIntelligence });
  }, [results, qc]);

  if (isLoading) {
    return (
      <div className="flex items-center justify-center gap-2 p-8 text-on-surface-variant">
        <Icon name="progress_activity" className="text-xl animate-spin motion-reduce:animate-none" />
        Searching…
      </div>
    );
  }

  if (isError) {
    return <div className="p-4 text-body text-status-failed">Search failed</div>;
  }

  if (!results) return null;

  if (results.length === 0) {
    return (
      <div className="p-8 text-center text-body-md text-on-surface-variant">
        No documents match <span className="italic text-on-surface">"{query}"</span>
      </div>
    );
  }

  return (
    <div className="space-y-4 p-4">
      <div className="flex items-center gap-2">
        <span className="rounded bg-primary/10 px-2 py-1 font-label text-micro font-bold text-primary">
          {results.length} {results.length === 1 ? "result" : "results"}
        </span>
        <span className="text-body-sm text-on-surface-variant">
          for <span className="italic text-on-surface">"{query}"</span>
        </span>
      </div>

      <ul className="space-y-3">
        {results.map((r) => (
          <li key={r.document_id}>
            <button
              type="button"
              className={cn(
                "group flex w-full gap-4 rounded-xl border border-outline-variant bg-surface-container-low/40 p-4 text-left shadow-sm transition-all hover:bg-surface-container-low",
                selectedId === r.document_id && "border-secondary bg-surface-container-low",
              )}
              onClick={() => onSelect(r.document_id)}
            >
              <SourceIcon sourceName={r.source_name} size="md" className="mt-0.5" />
              <div className="min-w-0 flex-1">
                <div className="flex items-start justify-between gap-3">
                  <h3 className="font-display text-lg font-bold text-on-surface group-hover:text-primary">
                    {r.title}
                  </h3>
                  <span className="shrink-0 font-label text-micro text-outline">
                    {Math.round(r.score * 100)}% match
                  </span>
                </div>
                <p className="mt-1 text-body-md text-on-surface-variant">
                  …{highlight(r.best_chunk, query)}…
                </p>
              </div>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

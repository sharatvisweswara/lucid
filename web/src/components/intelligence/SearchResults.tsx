import type { Components } from "react-markdown";
import { MarkdownContent } from "@/components/shared/MarkdownContent";
import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import type { SearchResult } from "@/data/types";
import {
  resolveSourceKind,
  SOURCE_KIND_REGISTRY,
  sourceKindColorClass,
} from "@/lib/registries/sourceKind";
import { cn, originLabel } from "@/lib/utils";

interface SearchResultsProps {
  query: string;
  results: SearchResult[];
  totalCount: number;
  searchLatencyMs: number;
  pageSize: number;
  selectedId: string | null;
  onSelect: (documentId: string) => void;
  onLoadMore?: () => void;
  loadingMore?: boolean;
  loadMoreError?: string | null;
}

const snippetMarkdownComponents: Components = {
  a: ({ children }) => (
    <span className="text-primary underline decoration-primary/40 underline-offset-2">{children}</span>
  ),
};

function relevanceConfig(score: number) {
  if (score >= 0.85) {
    return {
      label: "High Semantic Match",
      className: "border-status-ready/20 bg-status-ready/10 text-status-ready",
    };
  }
  if (score >= 0.7) {
    return {
      label: "Good Match",
      className: "border-primary/20 bg-primary/10 text-primary",
    };
  }
  return {
    label: "Relevant Match",
    className: "border-outline-variant bg-surface-container text-on-surface-variant",
  };
}

function sourceClassification(result: SearchResult): string {
  if (result.source_name === "note") return "Internal note";
  if (result.source_name === "email") return "Email thread";
  if (result.source_name === "calendar") return "Calendar event";
  if (result.source_name === "github") return "GitHub record";
  if (result.source_name === "jira") return "Jira issue";
  if (result.source_name === "rss") return "Feed article";
  if (result.content_type === "application/pdf") return "PDF document";
  if (result.content_type.includes("html")) return "Web article";
  if (result.content_type.includes("markdown")) return "Internal document";
  return "Reference document";
}

function documentTypeVisual(result: SearchResult) {
  if (result.content_type === "application/pdf") {
    return {
      icon: "picture_as_pdf",
      label: "PDF document",
      className: "bg-status-failed/10 text-status-failed",
    };
  }
  if (
    result.source_name === "url" ||
    result.source_name === "rss" ||
    result.content_type.includes("html")
  ) {
    return {
      icon: "article",
      label: "Web article",
      className: "bg-primary/10 text-primary",
    };
  }
  if (result.source_name === "note" || result.content_type.includes("markdown")) {
    return {
      icon: "notes",
      label: "Internal note",
      className: "bg-status-ready/10 text-status-ready",
    };
  }
  const kind = resolveSourceKind(result.source_name);
  const config = SOURCE_KIND_REGISTRY[kind];
  return {
    icon: config.icon,
    label: config.label,
    className: sourceKindColorClass(config.colorRole),
  };
}

/** Renders a completed search result list. */
export function SearchResults({
  query,
  results,
  totalCount,
  searchLatencyMs,
  pageSize,
  selectedId,
  onSelect,
  onLoadMore,
  loadingMore = false,
  loadMoreError = null,
}: SearchResultsProps) {
  if (results.length === 0) {
    return (
      <div className="p-8 text-center text-body-md text-on-surface-variant">
        No documents match <span className="italic text-on-surface">"{query}"</span>
      </div>
    );
  }

  return (
    <div className="space-y-4 p-4">
      <div className="rounded-2xl border border-outline-variant bg-surface-container-low px-4 py-3">
        <div className="flex flex-wrap items-center gap-2 text-body-sm">
          <span className="font-label text-label-md font-bold uppercase tracking-[0.18em] text-primary">
            {totalCount} Result{totalCount === 1 ? "" : "s"} Found
          </span>
          <span className="text-on-surface-variant">•</span>
          <span className="text-on-surface-variant">Search latency: {searchLatencyMs}ms</span>
        </div>
        <p className="mt-1 text-body-sm text-on-surface-variant">
          for <span className="italic text-on-surface">"{query}"</span>
        </p>
      </div>

      <ul className="space-y-3">
        {results.map((result) => {
          const relevance = relevanceConfig(result.score);
          const visual = documentTypeVisual(result);
          const origin = originLabel(result.source_meta);
          return (
            <li key={result.document_id}>
              <button
                type="button"
                className={cn(
                  "group flex w-full gap-4 rounded-2xl border border-outline-variant bg-surface-container-low/40 p-4 text-left shadow-sm transition-all hover:bg-surface-container-low",
                  selectedId === result.document_id && "border-secondary bg-surface-container-low",
                )}
                onClick={() => onSelect(result.document_id)}
              >
                <span
                  className={cn(
                    "mt-0.5 inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-xl",
                    visual.className,
                  )}
                  title={visual.label}
                >
                  <Icon name={visual.icon} className="text-[1.35rem]" />
                </span>
                <div className="min-w-0 flex-1">
                  <div className="flex items-start justify-between gap-3">
                    <h3 className="font-display text-lg font-bold text-on-surface group-hover:text-primary">
                      {result.title}
                    </h3>
                    <span className="shrink-0 font-label text-micro text-outline">
                      {Math.round(result.score * 100)}% match
                    </span>
                  </div>
                  <MarkdownContent
                    content={result.best_chunk}
                    components={snippetMarkdownComponents}
                    className="mt-1 text-body-md text-on-surface-variant [&_a]:text-primary [&_code]:text-on-surface [&_li]:my-0 [&_ol]:my-1 [&_p]:my-0 [&_p]:leading-[inherit] [&_ul]:my-1"
                  />
                  <div className="mt-3 flex flex-wrap items-center gap-2">
                    <span
                      className={cn(
                        "rounded-full border px-2.5 py-1 font-label text-micro font-bold uppercase tracking-wide",
                        relevance.className,
                      )}
                    >
                      {relevance.label}
                    </span>
                    <span className="rounded-full border border-outline-variant bg-surface px-2.5 py-1 font-label text-micro font-bold uppercase tracking-wide text-on-surface-variant">
                      {sourceClassification(result)}
                    </span>
                    {origin ? (
                      <span className="rounded-full border border-outline-variant bg-surface px-2.5 py-1 font-label text-micro text-outline">
                        {origin}
                      </span>
                    ) : null}
                  </div>
                </div>
              </button>
            </li>
          );
        })}
      </ul>

      {onLoadMore && results.length < totalCount ? (
        <div className="space-y-2">
          <Button
            type="button"
            variant="outline"
            onClick={onLoadMore}
            disabled={loadingMore}
            className="w-full"
          >
            {loadingMore
              ? "Loading…"
              : `Load ${Math.min(pageSize, totalCount - results.length)} More`}
          </Button>
          {loadMoreError ? (
            <p className="text-center text-body-sm text-status-failed">{loadMoreError}</p>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

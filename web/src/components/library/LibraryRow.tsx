import { SourceIcon, formatRelativeTime, originLabel } from "@/components/shared/SourceIcon";
import { StatusMarker } from "@/components/shared/StatusMarker";
import type { Document } from "@/data/types";
import { cn, unescapeMarkdown } from "@/lib/utils";

interface LibraryRowProps {
  document: Document;
  selected: boolean;
  onClick: () => void;
}

export function LibraryRow({ document: doc, selected, onClick }: LibraryRowProps) {
  const origin = originLabel(doc.source_meta);
  const snippet =
    doc.summary?.content?.replace(/[*#]/g, "").slice(0, 100) ??
    doc.normalized_content?.replace(/\n/g, " ").slice(0, 100) ??
    "";
  const snippetText = snippet.trim();
  const showMetaRow = doc.status !== "ready";

  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        "group flex w-full flex-col border-b border-outline-variant px-5 py-3 text-left transition-colors",
        selected
          ? "active-left-border bg-surface-container-low"
          : "hover:bg-surface-container",
      )}
    >
      <div className="mb-0 flex items-start justify-between gap-3">
        <div className="flex min-w-0 items-start gap-1.5">
          <SourceIcon sourceName={doc.source_name} streamKind={doc.stream_kind} />
          <h3 className="line-clamp-2 font-label text-label-lg font-medium leading-snug text-on-surface group-hover:text-secondary">
            {unescapeMarkdown(doc.title ?? "")}
          </h3>
        </div>
        <span className="font-label text-micro text-outline">
          {formatRelativeTime(doc.created_at)}
        </span>
      </div>
      {snippetText && (
        <p className="mt-0.5 line-clamp-2 font-label text-label-md text-on-surface-variant">
          {origin && (
            <span className="mr-1 align-middle font-label text-micro font-bold uppercase tracking-wider text-outline">
              {origin}
            </span>
          )}
          {snippetText}
        </p>
      )}
      {showMetaRow && (
        <div className="mt-1.5">
          <StatusMarker status={doc.status} />
        </div>
      )}
    </button>
  );
}

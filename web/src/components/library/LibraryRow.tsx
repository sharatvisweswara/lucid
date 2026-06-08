import { SourceIcon, formatRelativeTime, originLabel } from "@/components/shared/SourceIcon";
import { StatusMarker } from "@/components/shared/StatusMarker";
import type { Document } from "@/data/types";
import { cn } from "@/lib/utils";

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

  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        "group flex w-full flex-col border-b border-outline-variant p-5 text-left transition-colors",
        selected
          ? "active-left-border bg-surface-container-low"
          : "hover:bg-surface-container",
      )}
    >
      <div className="mb-2 flex items-start justify-between">
        <div className="flex items-center gap-2">
          <SourceIcon sourceName={doc.source_name} streamKind={doc.stream_kind} />
          {origin && (
            <span className="font-label text-micro font-bold uppercase tracking-wider text-outline">
              {origin}
            </span>
          )}
        </div>
        <span className="font-label text-micro text-outline">
          {formatRelativeTime(doc.created_at)}
        </span>
      </div>
      <h3 className="mb-2 line-clamp-2 font-label text-label-lg font-medium leading-snug text-on-surface group-hover:text-secondary">
        {doc.title}
      </h3>
      {snippet && (
        <p className="line-clamp-2 font-label text-label-md text-on-surface-variant">{snippet}</p>
      )}
      <div className="mt-3">
        <StatusMarker status={doc.status} />
      </div>
    </button>
  );
}

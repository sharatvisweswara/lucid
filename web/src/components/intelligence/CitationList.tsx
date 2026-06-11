import type { CitedChunk } from "@/data/types";
import { cn } from "@/lib/utils";

interface CitationListProps {
  citations: CitedChunk[];
  selectedId: string | null;
  onSelect: (chunk: CitedChunk) => void;
}

/** Numbered, clickable source list shared by Ask answers and Chat replies. */
export function CitationList({ citations, selectedId, onSelect }: CitationListProps) {
  if (citations.length === 0) return null;

  return (
    <section className="rounded-md border border-outline-variant">
      <h3 className="px-3 pt-3 pb-2 font-label text-micro font-bold uppercase tracking-widest text-on-surface-variant">
        Sources
      </h3>
      <ul>
        {citations.map((c, i) => (
          <li key={c.chunk_id} className="border-t border-outline-variant">
            <button
              type="button"
              className={cn(
                "w-full px-3 py-2.5 text-left hover:bg-surface-container-high",
                selectedId === c.document_id && "bg-surface-container-high",
              )}
              onClick={() => onSelect(c)}
            >
              <div className="flex items-baseline gap-1.5">
                <span className="text-body-sm font-medium text-secondary">[{i + 1}]</span>
                <span className="text-body font-medium text-on-surface">{c.title}</span>
                {(c.section_path || c.page) && (
                  <span className="text-body-sm text-on-surface-variant">
                    {c.section_path}
                    {c.page ? ` · p.${c.page}` : ""}
                  </span>
                )}
              </div>
              <p className="mt-0.5 line-clamp-2 text-body-sm text-on-surface-variant">
                {c.snippet}
              </p>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

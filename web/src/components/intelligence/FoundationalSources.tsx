import { Icon } from "@/components/ui/icon";
import type { CitedChunk } from "@/data/types";
import { cn } from "@/lib/utils";

interface FoundationalSourcesProps {
  citations: CitedChunk[];
  selectedId: string | null;
  onSelect: (chunk: CitedChunk) => void;
}

/** Card grid of cited sources shown beneath an Ask answer (prototype: "Foundational Sources"). */
export function FoundationalSources({ citations, selectedId, onSelect }: FoundationalSourcesProps) {
  if (citations.length === 0) return null;

  return (
    <section className="border-t border-outline-variant pt-4">
      <div className="mb-3 flex items-center gap-2">
        <Icon name="auto_awesome" className="text-base text-primary" />
        <h3 className="font-label text-micro font-bold uppercase tracking-widest text-on-surface-variant">
          {citations.length} Foundational {citations.length === 1 ? "Source" : "Sources"}
        </h3>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        {citations.map((c, i) => (
          <button
            key={c.chunk_id}
            type="button"
            onClick={() => onSelect(c)}
            className={cn(
              "group flex gap-3 rounded-xl border border-outline-variant bg-surface-container-low/40 p-3 text-left shadow-sm transition-all hover:bg-surface-container-low",
              selectedId === c.document_id && "border-secondary bg-surface-container-low",
            )}
          >
            <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-surface-container-high font-label text-caption font-bold text-secondary">
              {i + 1}
            </span>
            <span className="min-w-0 flex-1">
              <span className="block truncate font-display text-body font-bold text-on-surface group-hover:text-primary">
                {c.title}
              </span>
              {(c.section_path || c.page) && (
                <span className="block truncate font-label text-caption text-outline">
                  {c.section_path}
                  {c.page ? ` · p.${c.page}` : ""}
                </span>
              )}
              <span className="mt-1 line-clamp-2 block text-body-sm text-on-surface-variant">
                {c.snippet}
              </span>
            </span>
          </button>
        ))}
      </div>
    </section>
  );
}

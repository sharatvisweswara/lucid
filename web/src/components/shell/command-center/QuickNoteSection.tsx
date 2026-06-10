import { useState } from "react";
import { Icon } from "@/components/ui/icon";
import { Button } from "@/components/ui/button";
import { useIngestNote } from "@/data/hooks";
import type { DataClientError } from "@/data/types";

interface QuickNoteSectionProps {
  onIngested: () => void;
}

/** Derive a title from the first non-empty line of the note body. */
function deriveTitle(content: string): string {
  const firstLine = content.split("\n").map((l) => l.trim()).find(Boolean);
  if (!firstLine) return "Untitled note";
  return firstLine.length > 80 ? `${firstLine.slice(0, 80)}…` : firstLine;
}

export function QuickNoteSection({ onIngested }: QuickNoteSectionProps) {
  const [content, setContent] = useState("");
  const ingest = useIngestNote();

  const submit = () => {
    const body = content.trim();
    if (!body) return;
    ingest.mutate(
      { title: deriveTitle(body), content: body },
      {
        onSuccess: () => {
          setContent("");
          onIngested();
        },
      },
    );
  };

  const error = ingest.error as DataClientError | null;

  return (
    <section>
      <div className="mb-3 flex items-center gap-2">
        <Icon name="edit_note" className="text-xl text-primary" />
        <h3 className="font-display text-title font-semibold text-on-surface">Quick Note</h3>
      </div>
      <textarea
        value={content}
        onChange={(e) => setContent(e.target.value)}
        placeholder="Type your thoughts here…"
        className="h-48 w-full resize-none rounded-xl border border-outline-variant/60 bg-surface-container-low p-4 font-body text-body-md text-on-surface shadow-inner outline-none transition-colors focus:border-primary focus:ring-1 focus:ring-primary/20"
      />
      {error && (
        <p className="mt-2 font-label text-caption text-status-failed">{error.message}</p>
      )}
      <div className="mt-3 flex justify-end">
        <Button onClick={submit} disabled={!content.trim() || ingest.isPending}>
          {ingest.isPending ? "Saving…" : "Save note"}
        </Button>
      </div>
    </section>
  );
}

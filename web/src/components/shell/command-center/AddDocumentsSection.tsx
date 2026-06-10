import { useRef, useState } from "react";
import { Icon } from "@/components/ui/icon";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useIngestFile, useIngestUrl } from "@/data/hooks";
import type { DataClientError } from "@/data/types";
import { cn } from "@/lib/utils";

interface AddDocumentsSectionProps {
  onIngested: () => void;
}

const MAX_FILE_BYTES = 25 * 1024 * 1024;
const ACCEPTED = ".pdf,.md,.markdown,.txt,.png,.jpg,.jpeg,.webp";

export function AddDocumentsSection({ onIngested }: AddDocumentsSectionProps) {
  const [url, setUrl] = useState("");
  const [dragOver, setDragOver] = useState(false);
  const [fileError, setFileError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const ingestUrl = useIngestUrl();
  const ingestFile = useIngestFile();

  const submitUrl = () => {
    const value = url.trim();
    if (!value) return;
    ingestUrl.mutate(
      { url: value },
      {
        onSuccess: () => {
          setUrl("");
          onIngested();
        },
      },
    );
  };

  const handleFiles = (files: FileList | null) => {
    setFileError(null);
    const file = files?.[0];
    if (!file) return;
    if (file.size > MAX_FILE_BYTES) {
      setFileError("File exceeds the 25MB limit.");
      return;
    }
    ingestFile.mutate(file, { onSuccess: onIngested });
  };

  const urlError = ingestUrl.error as DataClientError | null;
  const fileMutationError = ingestFile.error as DataClientError | null;

  return (
    <section>
      <div className="mb-3 flex items-center gap-2">
        <Icon name="link" className="text-xl text-primary" />
        <h3 className="font-display text-title font-semibold text-on-surface">Documents &amp; Links</h3>
      </div>

      <div className="space-y-4">
        <div>
          <Input
            type="url"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && submitUrl()}
            placeholder="Paste a URL to capture…"
            className="h-10 w-full"
          />
          {urlError && (
            <p className="mt-2 font-label text-caption text-status-failed">{urlError.message}</p>
          )}
          <div className="mt-3 flex justify-end">
            <Button onClick={submitUrl} disabled={!url.trim() || ingestUrl.isPending}>
              {ingestUrl.isPending ? "Adding…" : "Capture"}
            </Button>
          </div>
        </div>

        <div
          role="button"
          tabIndex={0}
          onClick={() => inputRef.current?.click()}
          onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && inputRef.current?.click()}
          onDragOver={(e) => {
            e.preventDefault();
            setDragOver(true);
          }}
          onDragLeave={() => setDragOver(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragOver(false);
            handleFiles(e.dataTransfer.files);
          }}
          className={cn(
            "flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed bg-surface-container-low p-8 text-center transition-colors",
            dragOver ? "border-primary/60 bg-primary/5" : "border-outline-variant/40 hover:border-primary/50",
          )}
        >
          <Icon name="cloud_upload" className="mb-2 text-[32px] text-outline" />
          <p className="font-label text-label-md text-on-surface-variant">
            {ingestFile.isPending ? "Uploading…" : "Drag and drop files here"}
          </p>
          <p className="font-label text-caption italic text-outline">PDF, Markdown, or Images (Max 25MB)</p>
          <input
            ref={inputRef}
            type="file"
            accept={ACCEPTED}
            className="hidden"
            onChange={(e) => handleFiles(e.target.files)}
          />
        </div>
        {(fileError || fileMutationError) && (
          <p className="font-label text-caption text-status-failed">
            {fileError ?? fileMutationError?.message}
          </p>
        )}
      </div>
    </section>
  );
}

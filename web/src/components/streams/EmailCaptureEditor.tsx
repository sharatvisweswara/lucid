import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { useUpdateEmailCapture } from "@/data/hooks";
import type { DataClientError, EmailCaptureStrategy, Stream } from "@/data/types";
import { formatRelativeTime } from "@/lib/utils";

interface EmailCaptureChoicesProps {
  value: EmailCaptureStrategy;
  onChange: (strategy: EmailCaptureStrategy) => void;
  name: string;
}

/** The only two v1 email-admission choices, shared by setup and settings. */
export function EmailCaptureChoices({ value, onChange, name }: EmailCaptureChoicesProps) {
  return (
    <fieldset className="space-y-2">
      <legend className="font-label text-caption font-semibold uppercase tracking-wide text-outline">
        Capture mode
      </legend>
      <p className="text-small text-muted-foreground">
        Starred / Flagged uses only the standard IMAP <code>\Flagged</code> system flag.
      </p>
      <label className="flex cursor-pointer items-start gap-2 rounded-md border border-border p-3">
        <input
          type="radio"
          name={name}
          value="starred"
          checked={value === "starred"}
          onChange={() => onChange("starred")}
        />
        <span>
          <span className="block text-body-dense font-medium">Starred / Flagged</span>
          <span className="text-small text-muted-foreground">Capture only messages you mark.</span>
        </span>
      </label>
      <label className="flex cursor-pointer items-start gap-2 rounded-md border border-border p-3">
        <input
          type="radio"
          name={name}
          value="all"
          checked={value === "all"}
          onChange={() => onChange("all")}
        />
        <span>
          <span className="block text-body-dense font-medium">Capture all mail</span>
          <span className="text-small text-muted-foreground">Use the existing all-mail triage flow.</span>
        </span>
      </label>
    </fieldset>
  );
}

export function EmailCaptureEditor({ stream }: { stream: Stream }) {
  const current = stream.capture_status?.strategy ?? "starred";
  const [editing, setEditing] = useState(false);
  const [strategy, setStrategy] = useState<EmailCaptureStrategy>(current);
  const updateCapture = useUpdateEmailCapture();
  const updateError = updateCapture.error as DataClientError | null;
  const updateErrorRef = useRef<HTMLParagraphElement>(null);

  useEffect(() => {
    if (updateError) updateErrorRef.current?.focus();
  }, [updateError]);

  const status = stream.capture_status;
  const submit = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    updateCapture.mutate(
      { id: stream.id, data: { strategy } },
      { onSuccess: () => setEditing(false) },
    );
  };

  return (
    <section className="mt-3 border-t border-border pt-3" aria-label="Email capture status">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="text-small font-medium">{status?.label ?? "Starred / Flagged"}</p>
          <p className="text-micro text-muted-foreground">
            {status?.skipped_count ?? 0} skipped · {status?.pending_count ?? 0} pending
          </p>
          {status?.oldest_skipped_checked_at && (
            <p className="text-micro text-muted-foreground">
              Oldest recheck {formatRelativeTime(status.oldest_skipped_checked_at)}
            </p>
          )}
        </div>
        {!editing && (
          <Button
            size="sm"
            variant="outline"
            onClick={() => {
              updateCapture.reset();
              setStrategy(current);
              setEditing(true);
            }}
            aria-label="Edit capture mode"
          >
            Edit capture mode
          </Button>
        )}
      </div>
      {editing && (
        <form className="mt-3 space-y-3" onSubmit={submit}>
          <EmailCaptureChoices value={strategy} onChange={setStrategy} name={`capture-${stream.id}`} />
          {current === "starred" && strategy === "all" && (
            <p className="rounded-md bg-status-warning/10 p-2 text-small text-on-surface" role="status">
              This will capture the skipped backlog gradually.
            </p>
          )}
          {updateError && (
            <p
              className="text-small text-status-failed"
              ref={updateErrorRef}
              role="alert"
              tabIndex={-1}
            >
              {updateError.message ?? "Could not update capture mode."}
            </p>
          )}
          <div className="flex gap-2">
            <Button type="submit" disabled={updateCapture.isPending}>
              {updateCapture.isPending ? "Saving…" : strategy === "all" && current === "starred" ? "Confirm capture all mail" : "Save capture mode"}
            </Button>
            <Button
              type="button"
              variant="ghost"
              onClick={() => {
                updateCapture.reset();
                setStrategy(current);
                setEditing(false);
              }}
            >
              Cancel
            </Button>
          </div>
        </form>
      )}
    </section>
  );
}

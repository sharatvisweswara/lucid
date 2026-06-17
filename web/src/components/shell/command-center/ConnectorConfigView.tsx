import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { Input } from "@/components/ui/input";
import { useAddStream } from "@/data/hooks";
import type { DataClientError } from "@/data/types";
import type { ConnectorKind } from "./connectors";
import { CONNECTORS } from "./connectors";

interface ConnectorConfigViewProps {
  kind: ConnectorKind;
  onBack: () => void;
  onIngested: () => void;
}

function FieldError({ error }: { error: DataClientError | null }) {
  if (!error) return null;
  return <p className="mt-2 font-label text-caption text-status-failed">{error.message}</p>;
}

function RssConfig({ onIngested }: { onIngested: () => void }) {
  const [feedUrl, setFeedUrl] = useState("");
  const addStream = useAddStream();
  const error = addStream.error as DataClientError | null;

  const submit = () => {
    const value = feedUrl.trim();
    if (!value) return;
    addStream.mutate(
      { kind: "rss", url: value },
      { onSuccess: () => { setFeedUrl(""); onIngested(); } },
    );
  };

  return (
    <div className="space-y-4">
      <p className="font-body text-body-sm text-on-surface-variant">
        Hermione polls the feed on a schedule and adds new items to your inbox.
      </p>
      <div>
        <label className="mb-1 block font-label text-caption uppercase tracking-wide text-outline">
          Feed URL
        </label>
        <Input
          type="url"
          value={feedUrl}
          onChange={(e) => setFeedUrl(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && submit()}
          placeholder="https://news.ycombinator.com/rss"
          className="h-10 w-full"
        />
        <FieldError error={error} />
        <div className="mt-3 flex justify-end">
          <Button onClick={submit} disabled={!feedUrl.trim() || addStream.isPending}>
            {addStream.isPending ? "Initializing…" : "Initialize Stream"}
          </Button>
        </div>
      </div>
    </div>
  );
}

export function ConnectorConfigView({ kind, onBack, onIngested }: ConnectorConfigViewProps) {
  const connector = CONNECTORS.find((c) => c.kind === kind)!;

  return (
    <div className="flex h-full flex-col">
      <button
        type="button"
        onClick={onBack}
        className="mb-6 flex items-center gap-1 font-label text-body-sm text-on-surface-variant transition-colors hover:text-on-surface"
      >
        <Icon name="chevron_left" className="text-xl" />
        Back
      </button>

      <div className="mb-6 flex items-center gap-3">
        <span className="flex h-12 w-12 items-center justify-center rounded-xl bg-surface-container text-on-surface-variant">
          <Icon name={connector.icon} className="text-2xl" />
        </span>
        <div>
          <h3 className="font-display text-title font-semibold text-on-surface">{connector.label}</h3>
          <p className="font-label text-micro text-on-surface-variant">{connector.blurb}</p>
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto pr-1">
        {kind === "rss" && <RssConfig onIngested={onIngested} />}
      </div>
    </div>
  );
}

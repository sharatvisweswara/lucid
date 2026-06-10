import { useState } from "react";
import { Link } from "@tanstack/react-router";
import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { Input } from "@/components/ui/input";
import { useAddStream } from "@/data/hooks";
import type { DataClientError } from "@/data/types";
import { cn } from "@/lib/utils";

interface DataStreamsSectionProps {
  onIngested: () => void;
}

type ConnectorKind = "rss" | "email" | "github" | "jira";

interface Connector {
  kind: ConnectorKind;
  label: string;
  blurb: string;
  icon: string;
  /** RSS connects inline; the rest carry secrets and are configured in Settings. */
  inline: boolean;
}

const CONNECTORS: Connector[] = [
  { kind: "rss", label: "RSS Feed", blurb: "Aggregate news & blogs", icon: "rss_feed", inline: true },
  { kind: "email", label: "IMAP Email", blurb: "Sync your mail archive", icon: "mail", inline: false },
  { kind: "github", label: "GitHub", blurb: "Monitor code activity", icon: "account_tree", inline: false },
  { kind: "jira", label: "Jira", blurb: "Track task changes", icon: "view_kanban", inline: false },
];

export function DataStreamsSection({ onIngested }: DataStreamsSectionProps) {
  const [selected, setSelected] = useState<ConnectorKind>("rss");
  const [feedUrl, setFeedUrl] = useState("");
  const addStream = useAddStream();

  const submitRss = () => {
    const value = feedUrl.trim();
    if (!value) return;
    addStream.mutate(
      { kind: "rss", url: value },
      {
        onSuccess: () => {
          setFeedUrl("");
          onIngested();
        },
      },
    );
  };

  const active = CONNECTORS.find((c) => c.kind === selected)!;
  const error = addStream.error as DataClientError | null;

  return (
    <section>
      <div className="mb-3 flex items-center gap-2">
        <Icon name="cable" className="text-xl text-primary" />
        <h3 className="font-display text-title font-semibold text-on-surface">Data Streams</h3>
      </div>

      <p className="mb-3 font-label text-micro font-bold uppercase tracking-widest text-outline">
        Available sources
      </p>
      <div className="grid grid-cols-2 gap-3">
        {CONNECTORS.map((connector) => {
          const isActive = connector.kind === selected;
          return (
            <button
              key={connector.kind}
              type="button"
              onClick={() => setSelected(connector.kind)}
              className={cn(
                "flex flex-col items-center gap-2 rounded-xl border bg-surface-container-low p-3 text-center transition-colors",
                isActive
                  ? "border-secondary"
                  : "border-outline-variant/30 hover:border-secondary/60",
              )}
            >
              <span className="flex h-10 w-10 items-center justify-center rounded-lg bg-surface-container-high text-on-surface-variant">
                <Icon name={connector.icon} className="text-xl" />
              </span>
              <span className="font-label text-label-md font-bold text-on-surface">{connector.label}</span>
              <span className="font-label text-micro leading-tight text-on-surface-variant opacity-70">
                {connector.blurb}
              </span>
            </button>
          );
        })}
      </div>

      <div className="mt-5 border-t border-outline-variant/30 pt-4">
        {active.inline ? (
          <>
            <h4 className="mb-3 font-display text-title font-semibold text-on-surface">New RSS Feed</h4>
            <label className="mb-1 block font-label text-caption uppercase tracking-wide text-outline">
              Feed URL
            </label>
            <Input
              type="url"
              value={feedUrl}
              onChange={(e) => setFeedUrl(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && submitRss()}
              placeholder="https://news.ycombinator.com/rss"
              className="h-10"
            />
            {error && (
              <p className="mt-2 font-label text-caption text-status-failed">{error.message}</p>
            )}
            <Button
              onClick={submitRss}
              disabled={!feedUrl.trim() || addStream.isPending}
              className="mt-3 w-full"
            >
              {addStream.isPending ? "Initializing…" : "Initialize Stream"}
            </Button>
          </>
        ) : (
          <div className="rounded-xl bg-surface-container-low p-4">
            <p className="font-body text-body-sm text-on-surface-variant">
              {active.label} needs credentials. Configure it from Settings, where secrets are
              entered securely.
            </p>
            <Link
              to="/settings"
              className="mt-3 inline-flex items-center gap-1 font-label text-label-md font-semibold text-primary hover:underline"
            >
              Open Settings
              <Icon name="arrow_outward" className="text-base" />
            </Link>
          </div>
        )}
      </div>
    </section>
  );
}

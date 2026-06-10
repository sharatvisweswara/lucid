import { Icon } from "@/components/ui/icon";

export type ConnectorKind = "rss" | "email" | "github" | "jira";

interface Connector {
  kind: ConnectorKind;
  label: string;
  blurb: string;
  icon: string;
}

export const CONNECTORS: Connector[] = [
  { kind: "rss", label: "RSS Feed", blurb: "Aggregate news & blogs", icon: "rss_feed" },
  { kind: "email", label: "IMAP Email", blurb: "Sync your mail archive", icon: "mail" },
  { kind: "github", label: "GitHub", blurb: "Monitor code activity", icon: "account_tree" },
  { kind: "jira", label: "Jira", blurb: "Track task changes", icon: "view_kanban" },
];

interface DataStreamsSectionProps {
  onSelectConnector: (kind: ConnectorKind) => void;
}

export function DataStreamsSection({ onSelectConnector }: DataStreamsSectionProps) {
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
        {CONNECTORS.map((connector) => (
          <button
            key={connector.kind}
            type="button"
            onClick={() => onSelectConnector(connector.kind)}
            className="flex flex-col items-center gap-2 rounded-xl border border-outline-variant/30 bg-surface-container-low p-3 text-center transition-colors hover:border-secondary/60 hover:bg-surface-container"
          >
            <span className="flex h-10 w-10 items-center justify-center rounded-lg bg-surface-container-high text-on-surface-variant">
              <Icon name={connector.icon} className="text-xl" />
            </span>
            <span className="font-label text-label-md font-bold text-on-surface">{connector.label}</span>
            <span className="font-label text-micro leading-tight text-on-surface-variant opacity-70">
              {connector.blurb}
            </span>
          </button>
        ))}
      </div>
    </section>
  );
}

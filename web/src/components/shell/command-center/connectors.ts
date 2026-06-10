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

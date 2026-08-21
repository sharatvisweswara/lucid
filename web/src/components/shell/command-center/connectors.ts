export type ConnectorKind = "rss" | "email" | "slack";

interface Connector {
  kind: ConnectorKind;
  label: string;
  blurb: string;
  icon: string;
}

export const CONNECTORS: Connector[] = [
  { kind: "rss", label: "RSS Feed", blurb: "Aggregate news & blogs", icon: "rss_feed" },
  { kind: "email", label: "Email", blurb: "Capture selected IMAP mail", icon: "mail" },
  { kind: "slack", label: "Slack", blurb: "Snapshot selected channel conversations", icon: "forum" },
];

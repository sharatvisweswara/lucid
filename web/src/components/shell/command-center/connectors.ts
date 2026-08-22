export type ConnectorKind = "rss" | "email" | "github" | "jira" | "slack";

interface Connector {
  kind: ConnectorKind;
  label: string;
  blurb: string;
  icon: string;
}

export const CONNECTORS: Connector[] = [
  { kind: "rss", label: "RSS Feed", blurb: "Aggregate news & blogs", icon: "rss_feed" },
  { kind: "email", label: "Email", blurb: "Capture selected IMAP mail", icon: "mail" },
  { kind: "github", label: "GitHub", blurb: "Track pull requests", icon: "code" },
  { kind: "jira", label: "Jira", blurb: "Track project issues", icon: "assignment" },
  { kind: "slack", label: "Slack", blurb: "Snapshot selected channel conversations", icon: "forum" },
];

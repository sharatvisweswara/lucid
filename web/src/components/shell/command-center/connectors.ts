export type ConnectorKind = "rss" | "email" | "github" | "jira" | "slack" | "privacy" | "teller";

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
  { kind: "privacy", label: "Privacy", blurb: "Read card transactions and updates", icon: "credit_card" },
  { kind: "teller", label: "Teller", blurb: "Read bank transactions and balances", icon: "account_balance" },
];

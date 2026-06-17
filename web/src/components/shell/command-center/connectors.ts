export type ConnectorKind = "rss";

interface Connector {
  kind: ConnectorKind;
  label: string;
  blurb: string;
  icon: string;
}

export const CONNECTORS: Connector[] = [
  { kind: "rss", label: "RSS Feed", blurb: "Aggregate news & blogs", icon: "rss_feed" },
];

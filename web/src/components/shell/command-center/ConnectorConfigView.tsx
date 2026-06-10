import { useState } from "react";
import { Link } from "@tanstack/react-router";
import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { Input } from "@/components/ui/input";
import { useAddEmailStream, useAddGithubStream, useAddJiraStream, useAddStream } from "@/data/hooks";
import type { DataClientError } from "@/data/types";
import type { ConnectorKind } from "./DataStreamsSection";
import { CONNECTORS } from "./DataStreamsSection";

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

function EmailConfig({ onIngested }: { onIngested: () => void }) {
  const [host, setHost] = useState("");
  const [port, setPort] = useState("993");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [mailboxes, setMailboxes] = useState("INBOX");
  const addEmail = useAddEmailStream();
  const error = addEmail.error as DataClientError | null;

  const submit = () => {
    if (!host.trim() || !username.trim() || !password) return;
    addEmail.mutate(
      { host: host.trim(), port: Number(port) || 993, username: username.trim(), password, mailboxes: mailboxes.trim() || "INBOX" },
      { onSuccess: () => { setPassword(""); onIngested(); } },
    );
  };

  return (
    <div className="space-y-3">
      <div>
        <label className="mb-1 block font-label text-caption uppercase tracking-wide text-outline">IMAP Host</label>
        <Input value={host} onChange={(e) => setHost(e.target.value)} placeholder="imap.gmail.com" className="h-10 w-full" />
      </div>
      <div>
        <label className="mb-1 block font-label text-caption uppercase tracking-wide text-outline">Port</label>
        <Input type="number" value={port} onChange={(e) => setPort(e.target.value)} placeholder="993" className="h-10 w-full" />
      </div>
      <div>
        <label className="mb-1 block font-label text-caption uppercase tracking-wide text-outline">Username</label>
        <Input type="email" value={username} onChange={(e) => setUsername(e.target.value)} placeholder="you@example.com" className="h-10 w-full" />
      </div>
      <div>
        <label className="mb-1 block font-label text-caption uppercase tracking-wide text-outline">Password / App Token</label>
        <Input type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="••••••••" className="h-10 w-full" />
      </div>
      <div>
        <label className="mb-1 block font-label text-caption uppercase tracking-wide text-outline">Mailboxes</label>
        <Input value={mailboxes} onChange={(e) => setMailboxes(e.target.value)} placeholder="INBOX" className="h-10 w-full" />
        <p className="mt-1 font-label text-micro text-outline">Comma-separated list of mailboxes to sync.</p>
      </div>
      <FieldError error={error} />
      <div className="flex justify-end pt-1">
        <Button onClick={submit} disabled={!host.trim() || !username.trim() || !password || addEmail.isPending}>
          {addEmail.isPending ? "Connecting…" : "Connect Mailbox"}
        </Button>
      </div>
    </div>
  );
}

function GithubConfig({ onIngested }: { onIngested: () => void }) {
  const [ownerRepo, setOwnerRepo] = useState("");
  const [token, setToken] = useState("");
  const addGithub = useAddGithubStream();
  const error = addGithub.error as DataClientError | null;

  const submit = () => {
    if (!ownerRepo.trim() || !token) return;
    addGithub.mutate(
      { owner_repo: ownerRepo.trim(), token },
      { onSuccess: () => { setToken(""); onIngested(); } },
    );
  };

  return (
    <div className="space-y-3">
      <div>
        <label className="mb-1 block font-label text-caption uppercase tracking-wide text-outline">Repository</label>
        <Input value={ownerRepo} onChange={(e) => setOwnerRepo(e.target.value)} placeholder="owner/repo" className="h-10 w-full" />
      </div>
      <div>
        <label className="mb-1 block font-label text-caption uppercase tracking-wide text-outline">Personal Access Token</label>
        <Input type="password" value={token} onChange={(e) => setToken(e.target.value)} placeholder="ghp_…" className="h-10 w-full" />
        <p className="mt-1 font-label text-micro text-outline">Needs <code className="font-mono">repo</code> scope. Stored in the OS keyring.</p>
      </div>
      <FieldError error={error} />
      <div className="flex justify-end pt-1">
        <Button onClick={submit} disabled={!ownerRepo.trim() || !token || addGithub.isPending}>
          {addGithub.isPending ? "Connecting…" : "Connect Repository"}
        </Button>
      </div>
    </div>
  );
}

function JiraConfig({ onIngested }: { onIngested: () => void }) {
  const [siteUrl, setSiteUrl] = useState("");
  const [project, setProject] = useState("");
  const [email, setEmail] = useState("");
  const [token, setToken] = useState("");
  const [jql, setJql] = useState("");
  const addJira = useAddJiraStream();
  const error = addJira.error as DataClientError | null;

  const submit = () => {
    if (!siteUrl.trim() || !project.trim() || !email.trim() || !token) return;
    addJira.mutate(
      { site_url: siteUrl.trim(), project: project.trim(), email: email.trim(), token, jql: jql.trim() || undefined },
      { onSuccess: () => { setToken(""); onIngested(); } },
    );
  };

  return (
    <div className="space-y-3">
      <div>
        <label className="mb-1 block font-label text-caption uppercase tracking-wide text-outline">Site URL</label>
        <Input type="url" value={siteUrl} onChange={(e) => setSiteUrl(e.target.value)} placeholder="https://myteam.atlassian.net" className="h-10 w-full" />
      </div>
      <div>
        <label className="mb-1 block font-label text-caption uppercase tracking-wide text-outline">Project Key</label>
        <Input value={project} onChange={(e) => setProject(e.target.value)} placeholder="ENG" className="h-10 w-full" />
      </div>
      <div>
        <label className="mb-1 block font-label text-caption uppercase tracking-wide text-outline">Account Email</label>
        <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" className="h-10 w-full" />
      </div>
      <div>
        <label className="mb-1 block font-label text-caption uppercase tracking-wide text-outline">API Token</label>
        <Input type="password" value={token} onChange={(e) => setToken(e.target.value)} placeholder="••••••••" className="h-10 w-full" />
        <p className="mt-1 font-label text-micro text-outline">Generate one at id.atlassian.com/manage-profile/security. Stored in the OS keyring.</p>
      </div>
      <div>
        <label className="mb-1 block font-label text-caption uppercase tracking-wide text-outline">JQL Filter <span className="normal-case font-normal">(optional)</span></label>
        <Input value={jql} onChange={(e) => setJql(e.target.value)} placeholder="project = ENG AND status != Done" className="h-10 w-full" />
      </div>
      <FieldError error={error} />
      <div className="flex justify-end pt-1">
        <Button onClick={submit} disabled={!siteUrl.trim() || !project.trim() || !email.trim() || !token || addJira.isPending}>
          {addJira.isPending ? "Connecting…" : "Connect Jira"}
        </Button>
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
        {kind === "email" && <EmailConfig onIngested={onIngested} />}
        {kind === "github" && <GithubConfig onIngested={onIngested} />}
        {kind === "jira" && <JiraConfig onIngested={onIngested} />}
      </div>

      {(kind === "github" || kind === "jira" || kind === "email") && (
        <div className="mt-4 border-t border-outline-variant/30 pt-4">
          <p className="font-label text-micro text-outline">
            Manage existing streams (enable, disable, polling interval) from{" "}
            <Link to="/settings" className="text-primary hover:underline">Settings</Link>.
          </p>
        </div>
      )}
    </div>
  );
}

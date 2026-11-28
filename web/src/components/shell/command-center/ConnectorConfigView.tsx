import { useEffect, useRef, useState } from "react";
import { ChevronLeft, Landmark } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { Input } from "@/components/ui/input";
import { EmailCaptureChoices } from "@/components/streams/EmailCaptureEditor";
import {
  useAddEmailStream,
  useAddGithubStream,
  useAddJiraStream,
  useAddPrivacyStream,
  useAddStream,
  useSelectSlackChannels,
  useStartSlackOAuth,
  useStreams,
} from "@/data/hooks";
import type { DataClientError, EmailCaptureStrategy } from "@/data/types";
import type { ConnectorKind } from "./connectors";
import { CONNECTORS } from "./connectors";
import { PlaidConfig } from "./PlaidConfig";

interface ConnectorConfigViewProps {
  kind: ConnectorKind;
  onBack: () => void;
  onIngested: () => void;
}

function FieldError({
  error,
  elementRef,
}: {
  error: DataClientError | null;
  elementRef?: React.RefObject<HTMLParagraphElement | null>;
}) {
  if (!error) return null;
  return (
    <p
      className="mt-2 font-label text-caption text-status-failed"
      ref={elementRef}
      role="alert"
      tabIndex={elementRef ? -1 : undefined}
    >
      {error.message}
    </p>
  );
}

function safeErrorMessage(error: Pick<Error, "message"> | null, token: string): string | null {
  if (!error) return null;
  return token ? error.message.split(token).join("[redacted]") : error.message;
}

function useSubmissionGuard() {
  const submitting = useRef(false);
  return {
    start: () => {
      if (submitting.current) return false;
      submitting.current = true;
      return true;
    },
    finish: () => { submitting.current = false; },
  };
}

function RssConfig({ onIngested }: { onIngested: () => void }) {
  const [feedUrl, setFeedUrl] = useState("");
  const addStream = useAddStream();
  const submission = useSubmissionGuard();
  const error = addStream.error as DataClientError | null;

  const submit = () => {
    const value = feedUrl.trim();
    if (!value || !submission.start()) return;
    addStream.mutate(
      { kind: "rss", url: value },
      { onSuccess: () => { setFeedUrl(""); onIngested(); }, onSettled: submission.finish },
    );
  };

  return (
    <div className="space-y-4">
      <p className="font-body text-body-sm text-on-surface-variant">
        Lucid polls the feed on a schedule and adds new items to your inbox.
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
        {addStream.isPending && <p role="status">Validating connection and queueing first sync…</p>}
        <div className="mt-3 flex justify-end">
          <Button onClick={submit} disabled={!feedUrl.trim() || addStream.isPending}>
            {addStream.isPending ? "Validating connection…" : "Initialize Stream"}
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
  const [strategy, setStrategy] = useState<EmailCaptureStrategy>("starred");
  const [validationError, setValidationError] = useState<string | null>(null);
  const hostRef = useRef<HTMLInputElement>(null);
  const portRef = useRef<HTMLInputElement>(null);
  const usernameRef = useRef<HTMLInputElement>(null);
  const passwordRef = useRef<HTMLInputElement>(null);
  const submissionErrorRef = useRef<HTMLParagraphElement>(null);
  const addEmail = useAddEmailStream();
  const submission = useSubmissionGuard();
  const mutationError = addEmail.error as DataClientError | null;

  useEffect(() => {
    if (mutationError) submissionErrorRef.current?.focus();
  }, [mutationError]);

  const submit = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setValidationError(null);
    if (!host.trim() || !username.trim() || !password) {
      const invalidField = !host.trim()
        ? hostRef.current
        : !username.trim()
          ? usernameRef.current
          : passwordRef.current;
      setValidationError("Host, username, and password are required.");
      invalidField?.focus();
      return;
    }
    const parsedPort = Number(port);
    if (!Number.isInteger(parsedPort) || parsedPort < 1 || parsedPort > 65535) {
      setValidationError("Port must be between 1 and 65535.");
      portRef.current?.focus();
      return;
    }
    if (!submission.start()) return;
    addEmail.mutate(
      {
        host: host.trim(),
        port: parsedPort,
        username: username.trim(),
        password,
        mailboxes,
        email_capture: { strategy },
      },
      {
        onSuccess: () => {
          setPassword("");
          onIngested();
        },
        onSettled: submission.finish,
      },
    );
  };

  return (
    <form className="space-y-4" onSubmit={submit} noValidate>
      <p className="font-body text-body-sm text-on-surface-variant">
        Lucid connects read-only over IMAP. Your password is used only to create this connection.
      </p>
      <label className="block">
        <span className="mb-1 block font-label text-caption uppercase tracking-wide text-outline">Host</span>
        <Input ref={hostRef} required value={host} onChange={(event) => setHost(event.target.value)} placeholder="imap.example.com" className="h-10 w-full" />
      </label>
      <label className="block">
        <span className="mb-1 block font-label text-caption uppercase tracking-wide text-outline">Port</span>
        <Input ref={portRef} required type="number" min="1" max="65535" value={port} onChange={(event) => setPort(event.target.value)} className="h-10 w-full" />
      </label>
      <label className="block">
        <span className="mb-1 block font-label text-caption uppercase tracking-wide text-outline">Username</span>
        <Input ref={usernameRef} required value={username} onChange={(event) => setUsername(event.target.value)} autoComplete="username" className="h-10 w-full" />
      </label>
      <label className="block">
        <span className="mb-1 block font-label text-caption uppercase tracking-wide text-outline">Password</span>
        <Input ref={passwordRef} required type="password" value={password} onChange={(event) => setPassword(event.target.value)} autoComplete="new-password" className="h-10 w-full" />
      </label>
      <label className="block">
        <span className="mb-1 block font-label text-caption uppercase tracking-wide text-outline">Watched mailboxes</span>
        <Input value={mailboxes} onChange={(event) => setMailboxes(event.target.value)} placeholder="INBOX, Knowledge" className="h-10 w-full" />
      </label>
      <EmailCaptureChoices value={strategy} onChange={setStrategy} name="email-capture-strategy" />
      {(validationError || mutationError) && (
        <FieldError
          elementRef={mutationError ? submissionErrorRef : undefined}
          error={{ code: "email", message: validationError ?? mutationError!.message }}
        />
      )}
      {addEmail.isPending && <p role="status">Validating connection and queueing first sync…</p>}
      <div className="flex justify-end">
        <Button type="submit" disabled={addEmail.isPending}>
          {addEmail.isPending ? "Validating connection…" : "Initialize Stream"}
        </Button>
      </div>
    </form>
  );
}

function GithubConfig({ onIngested }: { onIngested: () => void }) {
  const [owner, setOwner] = useState("");
  const [repository, setRepository] = useState("");
  const [token, setToken] = useState("");
  const [validationError, setValidationError] = useState<string | null>(null);
  const [submissionError, setSubmissionError] = useState<string | null>(null);
  const ownerRef = useRef<HTMLInputElement>(null);
  const repositoryRef = useRef<HTMLInputElement>(null);
  const tokenRef = useRef<HTMLInputElement>(null);
  const submissionErrorRef = useRef<HTMLParagraphElement>(null);
  const addGithub = useAddGithubStream();
  const submission = useSubmissionGuard();

  useEffect(() => {
    if (submissionError) submissionErrorRef.current?.focus();
  }, [submissionError]);

  const submit = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setValidationError(null);
    setSubmissionError(null);
    if (!owner.trim() || !repository.trim() || !token) {
      const invalidField = !owner.trim()
        ? ownerRef.current
        : !repository.trim()
          ? repositoryRef.current
          : tokenRef.current;
      setValidationError("Owner, repository, and token are required.");
      invalidField?.focus();
      return;
    }
    if (!submission.start()) return;
    addGithub.mutate(
      { owner_repo: `${owner.trim()}/${repository.trim()}`, token },
      {
        onSuccess: () => {
          setToken("");
          onIngested();
        },
        onSettled: submission.finish,
        onError: (error) => {
          setSubmissionError(safeErrorMessage(error, token));
        },
      },
    );
  };

  const errorMessage = validationError ?? submissionError;
  return (
    <form className="space-y-4" onSubmit={submit} noValidate>
      <p className="font-body text-body-sm text-on-surface-variant">
        Lucid checks pull requests with your token and stores only the connection details needed for this stream.
      </p>
      <label className="block">
        <span className="mb-1 block font-label text-caption uppercase tracking-wide text-outline">Owner</span>
        <Input ref={ownerRef} required value={owner} onChange={(event) => setOwner(event.target.value)} placeholder="octo-org" className="h-10 w-full" autoComplete="organization" />
      </label>
      <label className="block">
        <span className="mb-1 block font-label text-caption uppercase tracking-wide text-outline">Repository</span>
        <Input ref={repositoryRef} required value={repository} onChange={(event) => setRepository(event.target.value)} placeholder="knowledge-base" className="h-10 w-full" />
      </label>
      <label className="block">
        <span className="mb-1 block font-label text-caption uppercase tracking-wide text-outline">Personal access token</span>
        <Input ref={tokenRef} required type="password" value={token} onChange={(event) => setToken(event.target.value)} autoComplete="new-password" className="h-10 w-full" />
      </label>
      {errorMessage && <FieldError elementRef={submissionError ? submissionErrorRef : undefined} error={{ code: "github", message: errorMessage }} />}
      {addGithub.isPending && <p role="status">Validating connection and queueing first sync…</p>}
      <div className="flex justify-end">
        <Button type="submit" disabled={addGithub.isPending}>{addGithub.isPending ? "Validating connection…" : "Initialize Stream"}</Button>
      </div>
    </form>
  );
}

function JiraConfig({ onIngested }: { onIngested: () => void }) {
  const [siteUrl, setSiteUrl] = useState("");
  const [project, setProject] = useState("");
  const [email, setEmail] = useState("");
  const [token, setToken] = useState("");
  const [jql, setJql] = useState("");
  const [validationError, setValidationError] = useState<string | null>(null);
  const [submissionError, setSubmissionError] = useState<string | null>(null);
  const siteUrlRef = useRef<HTMLInputElement>(null);
  const projectRef = useRef<HTMLInputElement>(null);
  const emailRef = useRef<HTMLInputElement>(null);
  const tokenRef = useRef<HTMLInputElement>(null);
  const submissionErrorRef = useRef<HTMLParagraphElement>(null);
  const addJira = useAddJiraStream();
  const submission = useSubmissionGuard();

  useEffect(() => {
    if (submissionError) submissionErrorRef.current?.focus();
  }, [submissionError]);

  const submit = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setValidationError(null);
    setSubmissionError(null);
    if (!siteUrl.trim() || !project.trim() || !email.trim() || !token) {
      const invalidField = !siteUrl.trim()
        ? siteUrlRef.current
        : !project.trim()
          ? projectRef.current
          : !email.trim()
            ? emailRef.current
            : tokenRef.current;
      setValidationError("Site URL, project, email, and token are required.");
      invalidField?.focus();
      return;
    }
    if (!submission.start()) return;
    addJira.mutate(
      { site_url: siteUrl.trim(), project: project.trim(), email: email.trim(), token, ...(jql.trim() ? { jql: jql.trim() } : {}) },
      {
        onSuccess: () => {
          setToken("");
          onIngested();
        },
        onSettled: submission.finish,
        onError: (error) => {
          setSubmissionError(safeErrorMessage(error, token));
        },
      },
    );
  };

  const errorMessage = validationError ?? submissionError;
  return (
    <form className="space-y-4" onSubmit={submit} noValidate>
      <p className="font-body text-body-sm text-on-surface-variant">
        Lucid checks issues from your Jira project using an API token stored only for this connection.
      </p>
      <label className="block">
        <span className="mb-1 block font-label text-caption uppercase tracking-wide text-outline">Site URL</span>
        <Input ref={siteUrlRef} required type="url" value={siteUrl} onChange={(event) => setSiteUrl(event.target.value)} placeholder="https://your-team.atlassian.net" className="h-10 w-full" />
      </label>
      <label className="block">
        <span className="mb-1 block font-label text-caption uppercase tracking-wide text-outline">Project</span>
        <Input ref={projectRef} required value={project} onChange={(event) => setProject(event.target.value)} placeholder="HERM" className="h-10 w-full" />
      </label>
      <label className="block">
        <span className="mb-1 block font-label text-caption uppercase tracking-wide text-outline">Email</span>
        <Input ref={emailRef} required type="email" value={email} onChange={(event) => setEmail(event.target.value)} autoComplete="email" placeholder="you@example.com" className="h-10 w-full" />
      </label>
      <label className="block">
        <span className="mb-1 block font-label text-caption uppercase tracking-wide text-outline">API token</span>
        <Input ref={tokenRef} required type="password" value={token} onChange={(event) => setToken(event.target.value)} autoComplete="new-password" className="h-10 w-full" />
      </label>
      <label className="block">
        <span className="mb-1 block font-label text-caption uppercase tracking-wide text-outline">JQL (optional)</span>
        <Input value={jql} onChange={(event) => setJql(event.target.value)} placeholder="project = HERM AND statusCategory != Done" className="h-10 w-full" />
      </label>
      {errorMessage && <FieldError elementRef={submissionError ? submissionErrorRef : undefined} error={{ code: "jira", message: errorMessage }} />}
      {addJira.isPending && <p role="status">Validating connection and queueing first sync…</p>}
      <div className="flex justify-end">
        <Button type="submit" disabled={addJira.isPending}>{addJira.isPending ? "Validating connection…" : "Initialize Stream"}</Button>
      </div>
    </form>
  );
}

function SlackConfig({ onIngested }: { onIngested: () => void }) {
  const [channelIds, setChannelIds] = useState("");
  const submissionErrorRef = useRef<HTMLParagraphElement>(null);
  const streams = useStreams();
  const startOAuth = useStartSlackOAuth();
  const selectChannels = useSelectSlackChannels();
  const submission = useSubmissionGuard();
  const pendingStream = streams.data?.find((stream) => stream.kind === "slack" && !stream.enabled);
  const activeStream = streams.data?.find((stream) => stream.kind === "slack" && stream.enabled);
  const error = (startOAuth.error ?? selectChannels.error) as DataClientError | null;

  useEffect(() => {
    if (selectChannels.error) submissionErrorRef.current?.focus();
  }, [selectChannels.error]);

  const connect = () => {
    startOAuth.mutate(undefined, {
      onSuccess: ({ authorize_url }) => window.location.assign(authorize_url),
    });
  };
  const activate = () => {
    if (!pendingStream) return;
    const values = [...new Set(channelIds.split(",").map((id) => id.trim()).filter(Boolean))];
    if (values.length < 1 || values.length > 3 || !submission.start()) return;
    selectChannels.mutate(
      { id: pendingStream.id, channelIds: values },
      { onSuccess: onIngested, onSettled: submission.finish },
    );
  };

  if (activeStream) {
    const selected = (activeStream.config?.channel_names as Record<string, string> | undefined) ?? {};
    const names = Object.values(selected);
    return (
      <div className="space-y-4">
        <p className="font-body text-body-sm text-on-surface-variant">
          Slack snapshots selected channels every 15 minutes and saves only conversation summaries.
        </p>
        <p className="font-label text-caption text-on-surface">
          Connected: {names.length ? names.map((name) => `#${name}`).join(", ") : "selected channels"}
        </p>
      </div>
    );
  }

  if (pendingStream) {
    const parsed = [...new Set(channelIds.split(",").map((id) => id.trim()).filter(Boolean))];
    const validationError =
      parsed.length < 1 || parsed.length > 3
        ? "Enter between one and three unique Slack channel IDs."
        : null;
    return (
      <div className="space-y-4">
        <p className="font-body text-body-sm text-on-surface-variant">
          Slack authorization is complete. Enter one to three approved channel IDs to activate
          summary snapshots. Individual messages are never stored.
        </p>
        <label className="block">
          <span className="mb-1 block font-label text-caption uppercase tracking-wide text-outline">
            Channel IDs
          </span>
          <Input
            value={channelIds}
            onChange={(event) => setChannelIds(event.target.value)}
            placeholder="C01234567, C07654321"
            className="h-10 w-full"
          />
        </label>
        {validationError && <FieldError error={{ code: "slack-validation", message: validationError }} />}
        <FieldError error={error} elementRef={error ? submissionErrorRef : undefined} />
        <div className="flex justify-end">
          <Button
            onClick={activate}
            disabled={parsed.length < 1 || parsed.length > 3 || selectChannels.isPending}
          >
            {selectChannels.isPending ? "Validating channels…" : "Activate snapshots"}
          </Button>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <p className="font-body text-body-sm text-on-surface-variant">
        Connect a locally administered Slack workspace with read-only OAuth. Lucid snapshots
        selected channels every 15 minutes and stores summaries of eligible conversations, never
        individual messages.
      </p>
      <FieldError error={error} />
      <div className="flex justify-end">
        <Button onClick={connect} disabled={startOAuth.isPending || streams.isLoading}>
          {startOAuth.isPending ? "Opening Slack…" : "Connect Slack"}
        </Button>
      </div>
    </div>
  );
}

function PrivacyConfig({ onIngested }: { onIngested: () => void }) {
  const [token, setToken] = useState("");
  const [historyStart, setHistoryStart] = useState(() =>
    new Date(Date.now() - 30 * 86400000).toISOString().slice(0, 10));
  const [error, setError] = useState<string | null>(null);
  const addPrivacy = useAddPrivacyStream();
  const submission = useSubmissionGuard();
  const submit = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!token.trim() || !historyStart || !submission.start()) return;
    setError(null);
    addPrivacy.mutate({ token: token.trim(), environment: "live", history_start: historyStart }, {
      onSuccess: () => { setToken(""); onIngested(); },
      onError: (failure) => setError(safeErrorMessage(failure, token.trim())),
      onSettled: submission.finish,
    });
  };
  return (
    <form onSubmit={submit} className="space-y-4">
      <p className="font-body text-body-sm text-on-surface-variant">
        Import transaction history and keep status changes up to date. Lucid reads
        your Privacy activity; it cannot create or change cards or make payments.
      </p>
      <label className="block space-y-1 font-label text-caption">
        <span>API key</span>
        <Input type="password" autoComplete="off" required value={token}
          onChange={(event) => setToken(event.target.value)} disabled={addPrivacy.isPending} />
      </label>
      <label className="block space-y-1 font-label text-caption">
        <span>Import transactions since</span>
        <Input type="date" required value={historyStart} min="2014-01-01"
          max={new Date().toISOString().slice(0, 10)} disabled={addPrivacy.isPending}
          onChange={(event) => setHistoryStart(event.target.value)} />
      </label>
      {error && <FieldError error={{ code: "privacy-setup", message: error }} />}
      {addPrivacy.isPending && <p role="status">Checking access and queueing the first sync…</p>}
      <div className="flex justify-end">
        <Button type="submit" disabled={!token.trim() || !historyStart || addPrivacy.isPending}>
          {addPrivacy.isPending ? "Checking connection…" : "Connect Privacy"}
        </Button>
      </div>
    </form>
  );
}

export function ConnectorConfigView({ kind, onBack, onIngested }: ConnectorConfigViewProps) {
  const connector = CONNECTORS.find((c) => c.kind === kind)!;

  return (
    <div className="relative flex h-full flex-col">
      <button
        type="button"
        onClick={onBack}
        className={`${kind === "plaid" ? "absolute right-0 top-1 z-10 px-1" : "mb-6"} flex items-center gap-1 font-label text-body-sm text-on-surface-variant transition-colors hover:text-on-surface`}
      >
        {kind === "plaid" ? <ChevronLeft size={16} aria-hidden="true" /> : <Icon name="chevron_left" className="text-xl" />}
        Back
      </button>

      <div className={`flex items-center gap-3 ${kind === "plaid" ? "mb-2 pr-14" : "mb-6"}`}>
        <span className="flex h-12 w-12 items-center justify-center rounded-xl bg-surface-container text-on-surface-variant">
          {kind === "plaid" ? <Landmark size={24} aria-hidden="true" /> : <Icon name={connector.icon} className="text-2xl" />}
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
        {kind === "slack" && <SlackConfig onIngested={onIngested} />}
        {kind === "privacy" && <PrivacyConfig onIngested={onIngested} />}
        {kind === "plaid" && <PlaidConfig onIngested={onIngested} />}
      </div>
    </div>
  );
}

import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { Input } from "@/components/ui/input";
import { EmailCaptureChoices } from "@/components/streams/EmailCaptureEditor";
import {
  useAddEmailStream,
  useAddStream,
  useSelectSlackChannels,
  useStartSlackOAuth,
  useStreams,
} from "@/data/hooks";
import type { DataClientError, EmailCaptureStrategy } from "@/data/types";
import type { ConnectorKind } from "./connectors";
import { CONNECTORS } from "./connectors";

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
  const [strategy, setStrategy] = useState<EmailCaptureStrategy>("starred");
  const [validationError, setValidationError] = useState<string | null>(null);
  const hostRef = useRef<HTMLInputElement>(null);
  const portRef = useRef<HTMLInputElement>(null);
  const usernameRef = useRef<HTMLInputElement>(null);
  const passwordRef = useRef<HTMLInputElement>(null);
  const submissionErrorRef = useRef<HTMLParagraphElement>(null);
  const addEmail = useAddEmailStream();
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
      setPassword("");
      setValidationError("Host, username, and password are required.");
      invalidField?.focus();
      return;
    }
    const parsedPort = Number(port);
    if (!Number.isInteger(parsedPort) || parsedPort < 1 || parsedPort > 65535) {
      setPassword("");
      setValidationError("Port must be between 1 and 65535.");
      portRef.current?.focus();
      return;
    }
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
        onError: () => setPassword(""),
      },
    );
  };

  return (
    <form className="space-y-4" onSubmit={submit} noValidate>
      <p className="font-body text-body-sm text-on-surface-variant">
        Hermione connects read-only over IMAP. Your password is used only to create this connection.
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
      <div className="flex justify-end">
        <Button type="submit" disabled={addEmail.isPending}>
          {addEmail.isPending ? "Initializing…" : "Initialize Stream"}
        </Button>
      </div>
    </form>
  );
}

function SlackConfig({ onIngested }: { onIngested: () => void }) {
  const [channelIds, setChannelIds] = useState("");
  const streams = useStreams();
  const startOAuth = useStartSlackOAuth();
  const selectChannels = useSelectSlackChannels();
  const pendingStream = streams.data?.find((stream) => stream.kind === "slack" && !stream.enabled);
  const activeStream = streams.data?.find((stream) => stream.kind === "slack" && stream.enabled);
  const error = (startOAuth.error ?? selectChannels.error) as DataClientError | null;

  const connect = () => {
    startOAuth.mutate(undefined, {
      onSuccess: ({ authorize_url }) => window.location.assign(authorize_url),
    });
  };
  const activate = () => {
    if (!pendingStream) return;
    const values = [...new Set(channelIds.split(",").map((id) => id.trim()).filter(Boolean))];
    if (values.length < 1 || values.length > 3) return;
    selectChannels.mutate(
      { id: pendingStream.id, channelIds: values },
      { onSuccess: onIngested },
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
        <FieldError error={error} />
        <div className="flex justify-end">
          <Button
            onClick={activate}
            disabled={parsed.length < 1 || parsed.length > 3 || selectChannels.isPending}
          >
            {selectChannels.isPending ? "Activating…" : "Activate snapshots"}
          </Button>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <p className="font-body text-body-sm text-on-surface-variant">
        Connect a locally administered Slack workspace with read-only OAuth. Hermione snapshots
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
        {kind === "slack" && <SlackConfig onIngested={onIngested} />}
      </div>
    </div>
  );
}

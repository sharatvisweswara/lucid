import { Icon } from "@/components/ui/icon";
import { useState } from "react";
import { AppShell } from "@/components/shell/AppShell";
import { SourceIcon } from "@/components/shared/SourceIcon";
import { StatusMarker } from "@/components/shared/StatusMarker";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  useAddStream,
  useCapabilities,
  useDeleteStream,
  usePollStream,
  useProcessingQueue,
  useReprocessDocument,
  useStreams,
  useUpdateStream,
} from "@/data/hooks";
import type { Stream } from "@/data/types";
import { formatRelativeTime } from "@/lib/utils";
import { getMockErrorInjection, setMockErrorInjection } from "@/data/mock/config";

function streamConfigSummary(stream: Stream): string {
  const cfg = stream.config ?? {};
  switch (stream.kind) {
    case "github": {
      const repos = cfg.repos as string[] | undefined;
      return repos?.join(", ") ?? stream.url;
    }
    case "jira": {
      const project = cfg.project as string | undefined;
      const jql = cfg.jql as string | undefined;
      return jql ? `${project ?? "?"} — JQL: ${jql}` : (project ?? stream.url);
    }
    case "email": {
      const username = cfg.username as string | undefined;
      const mailboxes = cfg.mailboxes as string[] | undefined;
      const mboxStr = mailboxes?.join(", ");
      return [username, mboxStr].filter(Boolean).join(" · ") || stream.url;
    }
    default:
      return stream.url;
  }
}

export function SettingsPage() {
  const [tab, setTab] = useState("sources");
  const { data: streams = [], isLoading: streamsLoading } = useStreams();
  const { data: capabilities } = useCapabilities();
  const { data: queue = [] } = useProcessingQueue();
  const pollStream = usePollStream();
  const updateStream = useUpdateStream();
  const deleteStream = useDeleteStream();
  const addStream = useAddStream();
  const reprocess = useReprocessDocument();

  const [feedUrl, setFeedUrl] = useState("");
  const [noteTitle, setNoteTitle] = useState("");
  const [noteContent, setNoteContent] = useState("");
  const [urlInput, setUrlInput] = useState("");
  const [mockErrors, setMockErrors] = useState(getMockErrorInjection());

  const devStreams = capabilities?.dev_streams ?? false;

  return (
    <AppShell title="Settings" detailMode="library" showDetail={false} layout="standard">
      <Tabs value={tab} onValueChange={setTab} className="flex h-full flex-col font-label">
        <div className="border-b border-border px-3 py-2">
          <TabsList>
            <TabsTrigger value="sources">Sources</TabsTrigger>
            <TabsTrigger value="processing">Processing</TabsTrigger>
            <TabsTrigger value="dev">Dev</TabsTrigger>
          </TabsList>
        </div>

        <div className="flex-1 overflow-auto p-4">
          {tab === "sources" && (
            <div className="mx-auto max-w-2xl space-y-6">
              <section>
                <h2 className="mb-3 text-title font-semibold">Subscriptions</h2>
                {streamsLoading ? (
                  <Icon name="progress_activity" className="text-xl animate-spin motion-reduce:animate-none" />
                ) : (
                  <ul className="space-y-3">
                    {streams
                      .filter((s) => devStreams || (s.kind !== "github" && s.kind !== "jira"))
                      .map((stream) => (
                        <li
                          key={stream.id}
                          className="rounded-lg border border-border p-3"
                        >
                          <div className="flex items-start justify-between gap-2">
                            <div className="flex min-w-0 gap-2.5">
                              <SourceIcon
                                sourceName={stream.kind}
                                streamKind={stream.kind}
                                size="sm"
                                className="mt-0.5 shrink-0"
                              />
                              <div className="min-w-0">
                                <p className="text-body-dense font-medium">
                                  {stream.title ?? stream.url}
                                </p>
                                <p className="text-small text-muted-foreground">
                                  {streamConfigSummary(stream)}
                                </p>
                                {stream.last_polled_at && (
                                  <p className="text-micro text-muted-foreground">
                                    Last polled {formatRelativeTime(stream.last_polled_at)}
                                  </p>
                                )}
                                {stream.consecutive_failures > 0 && (
                                  <p className="mt-1 flex items-center gap-1 text-micro text-status-failed">
                                    <Icon name="warning" className="text-xs" />
                                    {stream.consecutive_failures} failure
                                    {stream.consecutive_failures !== 1 ? "s" : ""} —{" "}
                                    {stream.last_error}
                                    {!stream.enabled &&
                                      (stream.kind === "github" || stream.kind === "jira") &&
                                      stream.last_error?.toLowerCase().includes("auth") && (
                                        <span className="ml-1">
                                          Re-authenticate via CLI (
                                          <code className="font-mono">
                                            task cli {stream.kind} add
                                          </code>
                                          ).
                                        </span>
                                      )}
                                  </p>
                                )}
                                {stream.kind === "email" && (
                                  <p className="mt-2 text-micro text-muted-foreground">
                                    Email credentials are configured via CLI only (
                                    <code className="font-mono">task cli mailbox add</code>
                                    ).
                                  </p>
                                )}
                                {(stream.kind === "github" || stream.kind === "jira") && (
                                  <p className="mt-2 text-micro text-muted-foreground">
                                    Credentials are configured via CLI only (
                                    <code className="font-mono">
                                      task cli {stream.kind} add
                                    </code>
                                    ).
                                  </p>
                                )}
                              </div>
                            </div>
                            <div className="flex shrink-0 items-center gap-2">
                              <div className="flex flex-col items-end gap-1">
                                <div className="flex items-center gap-1.5">
                                  <span className="text-micro text-muted-foreground">Inbox</span>
                                  <Switch
                                    checked={stream.mode === "inbox"}
                                    onCheckedChange={(inbox) =>
                                      updateStream.mutate({
                                        id: stream.id,
                                        data: { mode: inbox ? "inbox" : "capture" },
                                      })
                                    }
                                    aria-label="Inbox mode"
                                  />
                                </div>
                              </div>
                              <div className="flex items-center gap-1.5">
                                <span className="text-micro text-muted-foreground">Enabled</span>
                                <Switch
                                  checked={stream.enabled}
                                  onCheckedChange={(enabled) =>
                                    updateStream.mutate({ id: stream.id, data: { enabled } })
                                  }
                                  aria-label="Enable stream"
                                />
                              </div>
                              <Button
                                size="sm"
                                variant="outline"
                                onClick={() => pollStream.mutate(stream.id)}
                                disabled={pollStream.isPending}
                              >
                                <Icon name="refresh" className="text-sm" />
                                Poll
                              </Button>
                              <Button
                                size="sm"
                                variant="ghost"
                                onClick={() => deleteStream.mutate(stream.id)}
                                disabled={deleteStream.isPending}
                                aria-label="Remove stream"
                              >
                                <Icon name="delete" className="text-sm text-muted-foreground" />
                              </Button>
                            </div>
                          </div>
                        </li>
                      ))}
                  </ul>
                )}
              </section>

              <section>
                <h2 className="mb-3 text-title font-semibold">Add feed</h2>
                <div className="flex gap-2">
                  <Input
                    placeholder="RSS feed URL"
                    value={feedUrl}
                    onChange={(e) => setFeedUrl(e.target.value)}
                  />
                  <Button
                    onClick={() => {
                      if (feedUrl) {
                        addStream.mutate({ kind: "rss", url: feedUrl });
                        setFeedUrl("");
                      }
                    }}
                  >
                    Add
                  </Button>
                </div>
              </section>

              <section>
                <h2 className="mb-3 text-title font-semibold">Add URL</h2>
                <Input
                  placeholder="https://…"
                  value={urlInput}
                  onChange={(e) => setUrlInput(e.target.value)}
                />
              </section>

              <section>
                <h2 className="mb-3 text-title font-semibold">Add note</h2>
                <div className="space-y-2">
                  <Input
                    placeholder="Title"
                    value={noteTitle}
                    onChange={(e) => setNoteTitle(e.target.value)}
                  />
                  <textarea
                    className="min-h-24 w-full rounded-md border border-border bg-background p-2 text-body"
                    placeholder="Content (markdown)"
                    value={noteContent}
                    onChange={(e) => setNoteContent(e.target.value)}
                  />
                </div>
              </section>
            </div>
          )}

          {tab === "processing" && (
            <div className="mx-auto max-w-2xl">
              <h2 className="mb-3 text-title font-semibold">Processing queue</h2>
              {queue.length === 0 ? (
                <p className="text-body text-muted-foreground">No items processing or failed</p>
              ) : (
                <ul className="space-y-2">
                  {queue.map((doc) => (
                    <li
                      key={doc.id}
                      className="flex items-center justify-between rounded-md border border-border p-3"
                    >
                      <div>
                        <p className="text-body-dense font-medium">{doc.title}</p>
                        <StatusMarker status={doc.status} />
                        {doc.error_message && (
                          <p className="mt-1 text-small text-status-failed">{doc.error_message}</p>
                        )}
                      </div>
                      {doc.status === "failed" && (
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => reprocess.mutate(doc.id)}
                        >
                          Retry
                        </Button>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}

          {tab === "dev" && (
            <div className="mx-auto max-w-2xl space-y-4">
              <h2 className="text-title font-semibold">Phase 1 dev tools</h2>
              <div className="flex items-center justify-between rounded-md border border-border p-3">
                <div>
                  <p className="text-body-dense font-medium">Simulate fetch errors</p>
                  <p className="text-small text-muted-foreground">
                    Toggle to demo error states across the app
                  </p>
                </div>
                <Switch
                  checked={mockErrors}
                  onCheckedChange={(v) => {
                    setMockErrors(v);
                    setMockErrorInjection(v);
                  }}
                />
              </div>
              <p className="text-small text-muted-foreground">
                Mock latency: {import.meta.env.VITE_MOCK_LATENCY_MS ?? 300}ms (set{" "}
                <code className="font-mono">VITE_MOCK_LATENCY_MS</code> to change)
              </p>
            </div>
          )}
        </div>
      </Tabs>
    </AppShell>
  );
}

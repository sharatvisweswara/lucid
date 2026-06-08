import { AlertTriangle, Loader2, RefreshCw } from "lucide-react";
import { useState } from "react";
import { AppShell } from "@/components/shell/AppShell";
import { StatusMarker } from "@/components/shared/StatusMarker";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  useAddStream,
  usePollStream,
  useProcessingQueue,
  useReprocessDocument,
  useSettings,
  useStreams,
  useUpdateSettings,
  useUpdateStream,
} from "@/data/hooks";
import { formatRelativeTime } from "@/lib/utils";
import { getMockErrorInjection, setMockErrorInjection } from "@/data/mock/config";

export function SettingsPage() {
  const [tab, setTab] = useState("sources");
  const { data: streams = [], isLoading: streamsLoading } = useStreams();
  const { data: settings, isLoading: settingsLoading } = useSettings();
  const { data: queue = [] } = useProcessingQueue();
  const pollStream = usePollStream();
  const updateStream = useUpdateStream();
  const addStream = useAddStream();
  const updateSettings = useUpdateSettings();
  const reprocess = useReprocessDocument();

  const [feedUrl, setFeedUrl] = useState("");
  const [noteTitle, setNoteTitle] = useState("");
  const [noteContent, setNoteContent] = useState("");
  const [urlInput, setUrlInput] = useState("");
  const [mockErrors, setMockErrors] = useState(getMockErrorInjection());

  return (
    <AppShell title="Settings" detailMode="library" showDetail={false}>
      <Tabs value={tab} onValueChange={setTab} className="flex h-full flex-col">
        <div className="border-b border-border px-3 py-2">
          <TabsList>
            <TabsTrigger value="sources">Sources</TabsTrigger>
            <TabsTrigger value="processing">Processing</TabsTrigger>
            <TabsTrigger value="models">Models</TabsTrigger>
            <TabsTrigger value="dev">Dev</TabsTrigger>
          </TabsList>
        </div>

        <div className="flex-1 overflow-auto p-4">
          {tab === "sources" && (
            <div className="mx-auto max-w-2xl space-y-6">
              <section>
                <h2 className="mb-3 text-title font-semibold">Subscriptions</h2>
                {streamsLoading ? (
                  <Loader2 className="h-5 w-5 animate-spin motion-reduce:animate-none" />
                ) : (
                  <ul className="space-y-3">
                    {streams.map((stream) => (
                      <li
                        key={stream.id}
                        className="rounded-lg border border-border p-3"
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <p className="text-body-dense font-medium">
                              {stream.title ?? stream.url}
                            </p>
                            <p className="text-small text-muted-foreground">
                              {stream.kind} · {stream.url}
                            </p>
                            {stream.last_polled_at && (
                              <p className="text-micro text-muted-foreground">
                                Last polled {formatRelativeTime(stream.last_polled_at)}
                              </p>
                            )}
                            {stream.consecutive_failures > 0 && (
                              <p className="mt-1 flex items-center gap-1 text-micro text-status-failed">
                                <AlertTriangle className="h-3 w-3" />
                                {stream.consecutive_failures} failures — {stream.last_error}
                              </p>
                            )}
                            {stream.kind === "email" && (
                              <p className="mt-2 text-micro text-muted-foreground">
                                Email credentials are configured via CLI only (
                                <code className="font-mono">task cli mailbox add</code>
                                ).
                              </p>
                            )}
                          </div>
                          <div className="flex shrink-0 items-center gap-2">
                            <Switch
                              checked={stream.enabled}
                              onCheckedChange={(enabled) =>
                                updateStream.mutate({ id: stream.id, data: { enabled } })
                              }
                              aria-label="Enable stream"
                            />
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={() => pollStream.mutate(stream.id)}
                              disabled={pollStream.isPending}
                            >
                              <RefreshCw className="h-3.5 w-3.5" />
                              Poll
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

          {tab === "models" && settings && !settingsLoading && (
            <div className="mx-auto max-w-2xl space-y-4">
              <h2 className="text-title font-semibold">Model & retrieval config</h2>
              {(
                [
                  ["stream_poll_interval_seconds", "Poll interval (seconds)"],
                  ["stream_backfill_count", "Backfill count"],
                  ["stream_failure_threshold", "Failure threshold"],
                  ["embedding_model", "Embedding model"],
                  ["llm_model", "LLM model"],
                  ["embedding_base_url", "Embedding endpoint"],
                  ["llm_base_url", "LLM endpoint"],
                ] as const
              ).map(([key, label]) => (
                <div key={key} className="flex items-center justify-between gap-4">
                  <label className="text-body" htmlFor={key}>
                    {label}
                  </label>
                  <Input
                    id={key}
                    className="max-w-xs font-mono text-small"
                    defaultValue={String(settings[key])}
                    onBlur={(e) => {
                      const val = e.target.value;
                      const num = Number(val);
                      updateSettings.mutate({
                        [key]: Number.isFinite(num) && key.includes("_") ? num : val,
                      } as never);
                    }}
                  />
                </div>
              ))}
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

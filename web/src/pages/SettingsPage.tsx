import { Icon } from "@/components/ui/icon";
import { useState } from "react";
import { Landmark, RefreshCw } from "lucide-react";
import { useSearch } from "@tanstack/react-router";
import { AppShell } from "@/components/shell/AppShell";
import { SourceIcon } from "@/components/shared/SourceIcon";
import { StatusMarker } from "@/components/shared/StatusMarker";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { PlaidRetryTime, PlaidSubscriptionDetails } from "@/components/streams/PlaidSubscriptionDetails";
import { EmailCaptureEditor } from "@/components/streams/EmailCaptureEditor";
import {
  useCapabilities,
  useDeleteStream,
  usePollStream,
  useProcessingQueue,
  useReprocessDocument,
  useStreams,
  useUpdateStream,
} from "@/data/hooks";
import type { Stream } from "@/data/types";
import { cn, formatRelativeTime } from "@/lib/utils";
import { usePatchSearch } from "@/lib/navigation";
import { getMockErrorInjection, setMockErrorInjection } from "@/data/mock/config";
import { DEFAULT_BACKEND_ORIGIN, useBackendRuntime } from "@/data/runtime-context";
import { useTheme } from "@/hooks/useTheme";
import {
  BUILTIN_THEMES,
  SYSTEM_DARK_THEME_ID,
  SYSTEM_LIGHT_THEME_ID,
} from "@/theme/theme.registry";
import { ModelSettingsPanel } from "@/components/settings/models/ModelSettingsPanel";
import { SchedulesPanel } from "@/components/settings/schedules/SchedulesPanel";
import { ReaderSettings } from "@/components/settings/ReaderSettings";

function streamConfigSummary(stream: Stream): string {
  const cfg = stream.config ?? {};
  switch (stream.kind) {
    case "plaid":
      return cfg.environment === "sandbox" ? "Plaid Sandbox" : "Plaid";
    case "teller":
      return "Archived bank source";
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
  const search = useSearch({ strict: false }) as { tab?: string };
  const patchSearch = usePatchSearch();
  const { data: streamsRaw = [], isLoading: streamsLoading } = useStreams();
  const streams = [...streamsRaw].sort((a, b) => a.created_at.localeCompare(b.created_at));
  const { data: capabilities } = useCapabilities();
  const { data: queue = [] } = useProcessingQueue();
  const pollStream = usePollStream();
  const updateStream = useUpdateStream();
  const deleteStream = useDeleteStream();
  const [disconnectId, setDisconnectId] = useState<string | null>(null);
  const reprocess = useReprocessDocument();

  const [mockErrors, setMockErrors] = useState(getMockErrorInjection());
  const { theme, lightTheme, darkTheme, setLightTheme, setDarkTheme } = useTheme();
  const { mode, backendOrigin, setBackendOrigin, clearBackendOrigin, testBackendOrigin } =
    useBackendRuntime();
  const [draftOrigin, setDraftOrigin] = useState(backendOrigin ?? DEFAULT_BACKEND_ORIGIN);
  const [backendStatus, setBackendStatus] = useState<string | null>(null);
  const [backendError, setBackendError] = useState<string | null>(null);
  const [backendBusy, setBackendBusy] = useState(false);
  const mockMode = mode === "mock";

  // Re-sync the editable draft when the persisted backend origin changes, using the
  // render-phase update pattern (https://react.dev/learn/you-might-not-need-an-effect).
  const [syncedOrigin, setSyncedOrigin] = useState(backendOrigin);
  if (backendOrigin !== syncedOrigin) {
    setSyncedOrigin(backendOrigin);
    setDraftOrigin(backendOrigin ?? DEFAULT_BACKEND_ORIGIN);
  }

  const devStreams = capabilities?.dev_streams ?? false;

  const sections = [
    { id: "backend", label: "Backend" },
    { id: "sources", label: "Sources" },
    { id: "schedules", label: "Schedules" },
    { id: "models", label: "Models & providers" },
    { id: "appearance", label: "Appearance" },
    { id: "processing", label: "Processing" },
    { id: "dev", label: "Dev" },
  ] as const;
  const tab = sections.some((section) => section.id === search.tab) ? search.tab! : "backend";

  const testBackend = async (persist: boolean) => {
    setBackendBusy(true);
    setBackendError(null);
    setBackendStatus(null);
    try {
      const bootstrap = persist
        ? await setBackendOrigin(draftOrigin)
        : await testBackendOrigin(draftOrigin);
      setBackendStatus(
        `${bootstrap.product_name} ${bootstrap.backend_version}`,
      );
    } catch (error) {
      setBackendError(error instanceof Error ? error.message : String(error));
    } finally {
      setBackendBusy(false);
    }
  };

  return (
    <AppShell title="Settings" detailMode="library" showDetail={false}>
      <div className="flex h-full flex-col font-label sm:flex-row">
        {/* Sidebar nav */}
        <nav className="flex shrink-0 gap-0.5 overflow-x-auto border-b border-border p-2 sm:w-44 sm:flex-col sm:border-r sm:border-b-0 sm:p-3">
          {sections.map((s) => (
            <button
              key={s.id}
              aria-current={tab === s.id ? "page" : undefined}
              onClick={() => patchSearch({ tab: s.id === "backend" ? undefined : s.id, schedule: undefined, scheduleView: undefined, run: undefined })}
              className={cn(
                "shrink-0 rounded-md px-3 py-2 text-left text-body-dense transition-colors",
                tab === s.id
                  ? "bg-surface-container font-semibold text-on-surface"
                  : "text-muted-foreground hover:bg-surface-container-low hover:text-on-surface",
              )}
            >
              {s.label}
            </button>
          ))}
        </nav>

        {/* Content */}
        <div className="min-w-0 flex-1 overflow-auto p-4 sm:p-6">
          {tab === "backend" && (
            <div className="max-w-2xl space-y-6">
              <section className="rounded-2xl border border-border bg-surface-container-low p-5">
                <h2 className="text-heading font-semibold">Backend endpoint</h2>
                <p className="mt-2 text-body text-muted-foreground">
                  Lucid is running as a separate backend now. This client stores one backend
                  origin locally and reconnects there on the next launch.
                </p>
                <div className="mt-5 space-y-3">
                  <label
                    htmlFor="settings-backend-origin"
                    className="block text-caption font-semibold uppercase tracking-wide text-muted-foreground"
                  >
                    Backend Origin
                  </label>
                  <input
                    id="settings-backend-origin"
                    type="url"
                    value={draftOrigin}
                    disabled={mockMode}
                    aria-describedby="settings-backend-origin-help settings-backend-origin-error"
                    onChange={(event) => setDraftOrigin(event.target.value)}
                    placeholder={DEFAULT_BACKEND_ORIGIN}
                    className="h-11 w-full rounded-md border border-border bg-background px-3 text-body text-on-surface outline-none transition-shadow focus:ring-2 focus:ring-primary/30"
                  />
                  <p id="settings-backend-origin-help" className="text-micro text-muted-foreground">
                    Use the backend origin, for example {DEFAULT_BACKEND_ORIGIN}. Do not include{" "}
                    <code>/api</code>.
                  </p>
                  {mockMode && (
                    <p role="status" className="text-caption text-muted-foreground">
                      Mock mode is active. Backend connection settings are read-only and do not
                      probe or persist an endpoint.
                    </p>
                  )}
                  <div className="flex flex-wrap items-center gap-2">
                    <Button
                      onClick={() => void testBackend(false)}
                      disabled={mockMode || !draftOrigin.trim() || backendBusy}
                    >
                      {backendBusy ? "Testing…" : "Test"}
                    </Button>
                    <Button
                      onClick={() => void testBackend(true)}
                      disabled={mockMode || !draftOrigin.trim() || backendBusy}
                    >
                      Save
                    </Button>
                    {!mockMode && backendOrigin && (
                      <Button
                        variant="outline"
                        onClick={() => {
                          try {
                            clearBackendOrigin();
                            setDraftOrigin(DEFAULT_BACKEND_ORIGIN);
                            setBackendStatus(null);
                            setBackendError(null);
                          } catch (error) {
                            setBackendError(
                              error instanceof Error
                                ? error.message
                                : "Could not clear the saved backend origin.",
                            );
                          }
                        }}
                      >
                        Clear
                      </Button>
                    )}
                  </div>
                  <p
                    id="settings-backend-origin-error"
                    role={backendError ? "alert" : undefined}
                    className={backendError ? "text-caption text-status-failed" : "sr-only"}
                  >
                    {backendError ?? ""}
                  </p>
                  {backendStatus && (
                    <p className="text-caption text-primary" role="status" aria-live="polite">
                      {backendStatus}
                    </p>
                  )}
                </div>
              </section>
            </div>
          )}

          {tab === "schedules" && <SchedulesPanel />}
          {tab === "models" && <ModelSettingsPanel />}
          {tab === "sources" && (
            <div className="max-w-2xl space-y-6">
              <section>
                <h2 className="mb-4 text-heading font-semibold">Subscriptions</h2>
                {streamsLoading ? (
                  <Icon name="progress_activity" className="text-xl animate-spin motion-reduce:animate-none" />
                ) : (
                  <ul aria-label="Subscriptions" role="list" className="space-y-3">
                    {streams
                      .filter((s) => devStreams || (s.kind !== "github" && s.kind !== "jira"))
                      .map((stream) => (
                        <li
                          key={stream.id}
                          className="@container rounded-lg border border-border p-3"
                        >
                          <div className={cn("flex flex-col gap-3", stream.kind === "plaid"
                            ? "@min-[35rem]:flex-row @min-[35rem]:items-start @min-[35rem]:justify-between"
                            : "sm:flex-row sm:items-start sm:justify-between sm:gap-2")}>
                            <div className="flex min-w-0 gap-2.5">
                              {stream.kind === "plaid" ? (
                                <span aria-hidden="true" className="mt-0.5 flex size-6 shrink-0 items-center justify-center rounded-sm bg-surface-container text-triage-informational">
                                  <Landmark size={16} />
                                </span>
                              ) : <SourceIcon
                                sourceName={stream.kind}
                                streamKind={stream.kind}
                                size="sm"
                                className="mt-0.5 shrink-0"
                              />}
                              <div className="min-w-0">
                                {stream.kind === "plaid" ? (
                                  <PlaidSubscriptionDetails stream={stream} />
                                ) : <p className="text-body-dense font-medium">
                                  {stream.title ?? stream.url}
                                </p>}
                                <p className={cn("text-small text-muted-foreground", stream.kind === "plaid" && "mt-1.5")}>
                                  {streamConfigSummary(stream)}
                                </p>
                                {stream.sync_status && (
                                  <p role="status" className="text-micro text-muted-foreground">
                                    Sync {stream.sync_status}
                                  </p>
                                )}
                                {stream.last_polled_at && (
                                  <p className="text-micro text-muted-foreground">
                                    Last polled {formatRelativeTime(stream.last_polled_at)}
                                  </p>
                                )}
                                {stream.last_error && (
                                  <p className="mt-1 flex items-center gap-1 text-micro text-status-failed">
                                    <Icon name="warning" className="text-xs" />
                                    {stream.consecutive_failures > 0
                                      ? `${stream.consecutive_failures} failure${stream.consecutive_failures !== 1 ? "s" : ""}`
                                      : "Sync failed"} —{" "}
                                    {stream.last_error}
                                  </p>
                                )}
                                {stream.kind === "plaid" && <PlaidRetryTime stream={stream} />}
                                {stream.kind === "email" && <EmailCaptureEditor stream={stream} />}
                              </div>
                            </div>
                            {stream.kind !== "teller" && <div className="flex shrink-0 flex-wrap items-center gap-2">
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
                                <RefreshCw size={14} aria-hidden="true" />
                                Poll
                              </Button>
                              {stream.kind === "plaid" ? (
                                disconnectId === stream.id ? (
                                  <div className="w-full space-y-2 text-caption">
                                    <p>Disconnect this bank from Lucid? Imported records stay in your library.
                                      Revoke access in Plaid Portal or with your bank.
                                      {stream.config?.environment === "production" && " Paid Transactions billing can continue until access is revoked."}</p>
                                    <Button size="sm" variant="destructive" disabled={deleteStream.isPending}
                                      onClick={() => deleteStream.mutate(stream.id, { onSuccess: () => setDisconnectId(null) })}>
                                      Disconnect from Lucid
                                    </Button>
                                    <Button size="sm" variant="ghost" disabled={deleteStream.isPending} onClick={() => setDisconnectId(null)}>
                                      Cancel
                                    </Button>
                                    {deleteStream.isError && <p role="alert">Could not disconnect this bank. Try again.</p>}
                                  </div>
                                ) : <Button size="sm" variant="outline" onClick={() => {
                                  deleteStream.reset();
                                  setDisconnectId(stream.id);
                                }}>Disconnect bank</Button>
                              ) : <Button
                                size="sm"
                                variant="ghost"
                                onClick={() => deleteStream.mutate(stream.id)}
                                disabled={deleteStream.isPending}
                                aria-label="Remove stream"
                              >
                                <Icon name="delete" className="text-sm text-muted-foreground" />
                              </Button>}
                            </div>}
                          </div>
                        </li>
                      ))}
                  </ul>
                )}
              </section>

            </div>
          )}

          {tab === "processing" && (
            <div className="max-w-2xl">
              <h2 className="mb-4 text-heading font-semibold">Processing queue</h2>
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
                          disabled={reprocess.isPending}
                        >
                          {reprocess.isPending ? "Queuing…" : "Retry"}
                        </Button>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}

          {tab === "appearance" && (
            <div className="max-w-3xl space-y-6">
              <section aria-labelledby="theme-heading" className="space-y-6">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <h2 id="theme-heading" className="text-heading font-semibold">
                      Theme
                    </h2>
                    <p className="text-small text-muted-foreground">
                      Choose your preferred light and dark themes. The top-bar toggle switches between them.
                    </p>
                  </div>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => {
                      setLightTheme(SYSTEM_LIGHT_THEME_ID);
                      setDarkTheme(SYSTEM_DARK_THEME_ID);
                    }}
                    disabled={lightTheme === SYSTEM_LIGHT_THEME_ID && darkTheme === SYSTEM_DARK_THEME_ID}
                  >
                    Reset to default
                  </Button>
                </div>

                <div className="space-y-5">
                  {(
                    [
                      { label: "Light themes", appearance: "light", selected: lightTheme, onSelect: setLightTheme, radioGroup: "light-theme-selection" },
                      { label: "Dark themes", appearance: "dark", selected: darkTheme, onSelect: setDarkTheme, radioGroup: "dark-theme-selection" },
                    ] as const
                  ).map(({ label, appearance, selected, onSelect, radioGroup }) => {
                    const candidates = BUILTIN_THEMES.filter((t) => t.meta.appearance === appearance);
                    const headingId = `${appearance}-theme-heading`;
                    return (
                      <div key={appearance}>
                        <h3 id={headingId} className="mb-3 text-body-dense font-semibold text-on-surface">
                          {label}
                        </h3>
                        <ul
                          role="radiogroup"
                          aria-labelledby={headingId}
                          className="grid grid-cols-1 gap-3 md:grid-cols-2"
                        >
                          {candidates.map((candidateTheme) => {
                            const id = candidateTheme.meta.id;
                            const isSelected = id === selected;
                            const isActive = id === theme;
                            const swatches = [
                              candidateTheme.tokens.colors.surface.surface,
                              candidateTheme.tokens.colors.intent.primary,
                              candidateTheme.tokens.colors.intent.secondary,
                              candidateTheme.tokens.colors.content.onSurface,
                            ];

                            return (
                              <li key={id}>
                                <label
                                  htmlFor={`theme-${id}`}
                                  className={cn(
                                    "group relative flex cursor-pointer rounded-lg border border-border bg-surface-container-low p-3 transition-colors hover:border-outline",
                                    isActive && "border-primary bg-surface-container",
                                    !isActive && isSelected && "border-outline",
                                  )}
                                >
                                  <input
                                    id={`theme-${id}`}
                                    type="radio"
                                    name={radioGroup}
                                    value={id}
                                    checked={isSelected}
                                    onChange={() => onSelect(id)}
                                    className="peer sr-only"
                                    aria-describedby={`theme-description-${id}`}
                                  />
                                  <div className="absolute right-3 top-3 flex items-center gap-1 text-micro font-semibold text-primary">
                                    {isActive ? (
                                      <>
                                        <Icon name="check_circle" className="text-sm" aria-hidden="true" />
                                        <span>Active</span>
                                      </>
                                    ) : isSelected ? (
                                      <>
                                        <Icon name="radio_button_checked" className="text-sm" aria-hidden="true" />
                                        <span>Selected</span>
                                      </>
                                    ) : null}
                                  </div>
                                  <div className="w-full space-y-3 peer-focus-visible:outline-none peer-focus-visible:ring-2 peer-focus-visible:ring-ring/40 peer-focus-visible:ring-offset-2 peer-focus-visible:ring-offset-background">
                                    <div>
                                      <p className="pr-20 text-body-dense font-semibold text-on-surface">
                                        {candidateTheme.meta.name}
                                      </p>
                                      <p
                                        id={`theme-description-${id}`}
                                        className="mt-1 text-small text-muted-foreground"
                                      >
                                        {candidateTheme.meta.description}
                                      </p>
                                    </div>
                                    <div className="flex items-center gap-2" aria-hidden="true">
                                      {swatches.map((swatch) => (
                                        <span
                                          key={swatch}
                                          className="h-6 w-6 rounded-full border border-outline-variant"
                                          style={{ backgroundColor: swatch }}
                                        />
                                      ))}
                                    </div>
                                  </div>
                                </label>
                              </li>
                            );
                          })}
                        </ul>
                      </div>
                    );
                  })}
                </div>
              </section>
              <ReaderSettings />
            </div>
          )}

          {tab === "dev" && (
            <div className="max-w-2xl space-y-4">
              <h2 className="mb-4 text-heading font-semibold">Phase 1 dev tools</h2>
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
      </div>
    </AppShell>
  );
}

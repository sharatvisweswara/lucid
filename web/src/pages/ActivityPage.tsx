import { Link } from "@tanstack/react-router";
import { useState } from "react";
import { AppShell } from "@/components/shell/AppShell";
import { Icon } from "@/components/ui/icon";
import { Button } from "@/components/ui/button";
import { activityCountLabel, activityDuration, activityStatuses, activityTime } from "@/components/activity/activityPresentation";
import { useActivity } from "@/data/hooks";
import type { ActivityCategory, ActivityEvent, ActivityStatus } from "@/data/types";
import { cn } from "@/lib/utils";

function EventReferences({ event }: { event: ActivityEvent }) {
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 font-label text-caption text-on-surface-variant">
      {event.source_name ? <span className="break-words">{event.source_name}</span> : null}
      {event.category === "scheduled_ai" && event.run_id && <Link to="/settings" search={{ tab: "schedules", run: event.run_id }} className="text-secondary underline-offset-4 hover:underline">View scheduled run</Link>}
      {event.document_id ? (
        <Link to="/library" search={{ selected: event.document_id }} className="inline-flex min-w-0 items-center gap-1 text-secondary underline-offset-4 hover:underline">
          <Icon name="article" className="shrink-0 text-sm" />
          <span className="break-words">{event.document_title || "Open document"}</span>
        </Link>
      ) : null}
      {event.stream_id ? (
        <Link to="/settings" search={{ tab: "sources" }} className="text-secondary underline-offset-4 hover:underline">Source settings</Link>
      ) : null}
    </div>
  );
}

function ActivityRow({ event, current = false, onFollowRun }: { event: ActivityEvent; current?: boolean; onFollowRun: (runId: string) => void }) {
  const presentation = activityStatuses[event.status];
  const duration = activityDuration(event.duration_ms);
  const counts = Object.entries(event.counts);
  return (
    <article className={cn("min-w-0", current ? "rounded-xl border border-secondary/20 bg-surface-container-low p-4" : "border-b border-outline-variant py-4 last:border-0")}>
      <div className="flex items-start gap-3">
        <span className={cn("mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-surface-container", presentation.color)}>
          <Icon name={presentation.icon} className={cn("text-lg", current && event.status === "running" && "animate-spin motion-reduce:animate-none")} />
        </span>
        <div className="min-w-0 flex-1 space-y-1.5">
          <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
            <h3 className="break-words font-label text-body font-semibold text-on-surface">{event.title}</h3>
            <time dateTime={event.occurred_at} title={new Date(event.occurred_at).toISOString()} className="shrink-0 font-label text-caption tabular-nums text-on-surface-variant">{activityTime(event.occurred_at)}</time>
          </div>
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1 font-label text-caption">
            <span className={cn("font-semibold", presentation.color)}>{event.status === "running" && !current ? "Started" : presentation.label}</span>
            <span className="text-outline" aria-hidden>·</span>
            <span className="text-on-surface-variant">{event.category === "sync" ? "Source sync" : event.category === "scheduled_ai" ? "Scheduled AI" : "Processing"}</span>
            {duration ? <span className="text-on-surface-variant">· {duration}</span> : null}
          </div>
          <p className="break-words font-body text-body-sm leading-relaxed text-on-surface-variant">{event.message}</p>
          <EventReferences event={event} />
          {counts.length ? (
            <dl className="flex flex-wrap gap-x-4 gap-y-1 pt-1 font-label text-caption text-on-surface-variant">
              {counts.map(([key, value]) => <div key={key} className="flex gap-1"><dd className="font-semibold tabular-nums text-on-surface">{value.toLocaleString()}</dd><dt>{activityCountLabel(key)}</dt></div>)}
            </dl>
          ) : null}
          <details className="pt-1 font-label text-caption text-on-surface-variant">
            <summary className="w-fit cursor-pointer rounded py-1 text-outline hover:text-on-surface focus-visible:outline-2 focus-visible:outline-secondary">Run details</summary>
            <dl className="mt-1 space-y-1 rounded-lg bg-surface-container p-3">
              <div><dt className="inline font-semibold">Stage: </dt><dd className="inline break-all">{event.stage.replaceAll("_", " ")}</dd></div>
              <div><dt className="inline font-semibold">Run: </dt><dd className="inline break-all font-mono">{event.run_id}</dd></div>
              <div className="pt-1"><Button type="button" variant="outline" size="sm" onClick={() => onFollowRun(event.run_id)}>Follow this run</Button></div>
              <div><dt className="inline font-semibold">Event: </dt><dd className="inline break-all font-mono">{event.id}</dd></div>
              {event.stream_id ? <div><dt className="inline font-semibold">Source: </dt><dd className="inline break-all font-mono">{event.stream_id}</dd></div> : null}
            </dl>
          </details>
        </div>
      </div>
    </article>
  );
}

export function ActivityPage() {
  const [category, setCategory] = useState<ActivityCategory | "">("");
  const [status, setStatus] = useState<ActivityStatus | "">("");
  const [cursors, setCursors] = useState<string[]>([]);
  const [runId, setRunId] = useState<string | null>(null);
  const before = cursors.at(-1);
  const head = useActivity();
  const filtered = Boolean(category || status || before || runId);
  const history = useActivity({ ...(category ? { category } : {}), ...(status ? { status } : {}), ...(before ? { before } : {}), ...(runId ? { run_id: runId } : {}) }, filtered);
  const query = filtered ? history : head;
  const feed = query.data;
  const active = head.data?.active ?? [];
  const stale = head.isError;
  const live = !before;

  function followRun(id: string) {
    setRunId(id); setCategory(""); setStatus(""); setCursors([]);
  }

  function changeFilter(kind: "category" | "status", value: string) {
    setCursors([]);
    if (kind === "category") setCategory(value as ActivityCategory | "");
    else setStatus(value as ActivityStatus | "");
  }

  return (
    <AppShell title="Activity" detailMode="library" showDetail={false}>
      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto w-full max-w-5xl space-y-7 p-4 pb-16 sm:p-6 lg:p-8">
          <header className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="font-display text-2xl font-bold text-on-surface">Behind the scenes</h2>
              <p className="mt-1 max-w-xl font-body text-body-sm leading-relaxed text-on-surface-variant">Source checks, document processing and scheduled AI runs, from start to outcome.</p>
            </div>
            <Button type="button" variant="outline" disabled={head.isFetching || query.isFetching} onClick={() => { void head.refetch(); if (filtered) void history.refetch(); }}>
              <Icon name="refresh" className={cn("text-base", head.isFetching && "animate-spin motion-reduce:animate-none")} />Refresh
            </Button>
          </header>

          {stale ? <div role="alert" className="rounded-xl border border-error/20 bg-error-container p-4 font-label text-body-sm text-status-failed">Activity could not refresh. {head.data ? "Showing the last known state; work may have changed." : "Backend activity is unavailable."} Check your backend connection or use Refresh to retry.</div> : null}

          <section aria-labelledby="activity-now" className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 id="activity-now" className="font-label text-body font-bold text-on-surface">Now</h2>
              <span className={cn("inline-flex items-center gap-1.5 font-label text-caption", stale || head.data?.worker_status === "offline" ? "text-status-failed" : "text-on-surface-variant")}>
                <span className={cn("h-1.5 w-1.5 rounded-full", stale || head.data?.worker_status === "offline" ? "bg-current" : head.data?.worker_status === "online" ? "bg-secondary" : "bg-outline")} aria-hidden />
                {stale ? "Last known state" : head.isPending ? "Checking worker…" : head.data?.worker_status === "online" ? "Worker online" : head.data?.worker_status === "offline" ? "Worker offline" : "Worker status unknown"}
              </span>
            </div>
            {head.isPending ? <p role="status" className="rounded-xl border border-outline-variant p-5 font-body text-body-sm text-on-surface-variant">Checking current work…</p> : active.length ? (
              <div className="grid gap-3 lg:grid-cols-2">{active.map((event) => <ActivityRow key={event.id} event={event} current onFollowRun={followRun} />)}</div>
            ) : head.data ? (
              <div className="flex items-center gap-3 rounded-xl border border-outline-variant bg-surface-container-low p-5">
                <Icon name={stale ? "cloud_off" : "done_all"} className="text-2xl text-outline" />
                <div><p className="font-label text-body-sm font-semibold text-on-surface">{stale || head.data.worker_status === "unknown" ? "Current work cannot be confirmed" : "No work in progress"}</p><p className="mt-1 font-body text-body-sm text-on-surface-variant">{head.data.worker_status === "offline" ? "The worker is offline. Queued work will wait until it reconnects." : head.data.worker_status === "unknown" ? "Worker status is unavailable. Use Refresh to check again." : "Operations appear here while queued or running."}</p></div>
              </div>
            ) : null}
            {active.length === 50 ? <p className="font-label text-caption text-outline">Showing the 50 most recent active operations.</p> : null}
          </section>

          <section aria-labelledby="activity-history">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-outline-variant pb-4">
              <div>
                <h2 id="activity-history" className="font-label text-body font-bold text-on-surface">History</h2>
                <p className="mt-1 font-label text-caption text-on-surface-variant">{live ? "Newest first · refreshes every 3 seconds" : "Older history · current work still refreshes above"}</p>
              </div>
              <div className="flex flex-wrap gap-2">
                <label className="flex items-center gap-2 font-label text-caption text-on-surface-variant">Type
                  <select aria-label="Activity type" value={category} onChange={(event) => changeFilter("category", event.target.value)} className="max-w-full rounded-lg border border-outline-variant bg-surface px-2 py-2 text-on-surface focus:outline-secondary">
                    <option value="">All types</option><option value="sync">Source syncs</option><option value="processing">Processing</option><option value="scheduled_ai">Scheduled AI</option>
                  </select>
                </label>
                <label className="flex items-center gap-2 font-label text-caption text-on-surface-variant">Outcome
                  <select aria-label="Activity outcome" value={status} onChange={(event) => changeFilter("status", event.target.value)} className="max-w-full rounded-lg border border-outline-variant bg-surface px-2 py-2 text-on-surface focus:outline-secondary">
                    <option value="">All outcomes</option><option value="queued">Queued</option><option value="running">Started</option><option value="succeeded">Completed</option><option value="failed">Failed</option><option value="skipped">Skipped</option><option value="interrupted">Interrupted</option><option value="cancelled">Cancelled</option>
                  </select>
                </label>
              </div>
            </div>
            {runId ? <div className="mt-3 flex flex-wrap items-center gap-2 rounded-lg bg-surface-container px-3 py-2 font-label text-caption text-on-surface-variant"><span>Following run</span><code className="min-w-0 break-all">{runId}</code><Button type="button" variant="ghost" size="sm" onClick={() => { setRunId(null); setCursors([]); }}>Clear run filter</Button></div> : null}
            {query.isError && (!stale || before) ? <div role="alert" className="my-4 rounded-lg bg-error-container p-4 font-label text-body-sm text-status-failed">History could not refresh.{feed ? " The events below are from the last successful update." : " Use Refresh to try again."}</div> : null}
            {query.isPending ? <p role="status" className="py-10 text-center font-body text-body-sm text-on-surface-variant">Loading activity…</p> : feed?.items.length ? (
              <div aria-label="Activity events">{feed.items.map((event) => <ActivityRow key={event.id} event={event} onFollowRun={followRun} />)}</div>
            ) : feed ? (
              <div className="py-12 text-center"><Icon name="history" className="text-3xl text-outline" /><p className="mt-3 font-label text-body font-semibold text-on-surface">{category || status || before || runId ? "No matching activity" : "Activity will appear here"}</p><p className="mx-auto mt-2 max-w-sm font-body text-body-sm text-on-surface-variant">{category || status || runId ? "Try another type or outcome, or clear the run filter to see more events." : "Connect a source or add a document. Checks and processing stages will be recorded here."}</p></div>
            ) : null}
            <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-outline-variant pt-4">
              <div className="font-label text-caption text-on-surface-variant">
                {feed ? <p>Updated <time dateTime={feed.observed_at}>{activityTime(feed.observed_at)}</time>{query.isError ? " · stale" : ""}</p> : null}
                <p className="mt-1">History starts with this update; earlier logs are not included.</p>
              </div>
              <div className="flex items-center gap-2">
                {before ? <Button type="button" variant="ghost" onClick={() => setCursors([])}>Latest</Button> : null}
                {before ? <Button type="button" variant="outline" onClick={() => setCursors((previous) => previous.slice(0, -1))}>Newer</Button> : null}
                <Button type="button" variant="outline" disabled={!feed?.next_cursor || query.isFetching} onClick={() => { if (feed?.next_cursor) setCursors((previous) => [...previous, feed.next_cursor!]); }}>Older<Icon name="arrow_forward" className="text-sm" /></Button>
              </div>
            </footer>
          </section>
        </div>
      </div>
    </AppShell>
  );
}

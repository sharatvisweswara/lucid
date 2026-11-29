import { useState } from "react";
import { useSearch } from "@tanstack/react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { idempotencyKey } from "@/data/requestKey";
import { Button } from "@/components/ui/button";
import { dataClient } from "@/data";
import { activeRun, type Schedule, type SchedulesApi } from "@/data/schedules";
import { usePatchSearch } from "@/lib/navigation";
import { ScheduleEditor } from "./ScheduleEditor";
import { RunHistory, ScheduleRunDetail } from "./ScheduleRuns";
import { repeatLabel, scheduleTime } from "./recurrence";

export function SchedulesPanel() {
  const api = dataClient.schedules;
  if (!api)
    return (
      <section>
        <h2 className="text-heading font-semibold">Schedules</h2>
        <p className="mt-2 text-body">Connect a backend in Settings to run scheduled AI jobs.</p>
      </section>
    );
  return <Schedules api={api} />;
}

function Schedules({ api }: { api: SchedulesApi }) {
  const search = useSearch({ strict: false }) as { schedule?: string; scheduleView?: string; run?: string };
  const patch = usePatchSearch();
  const client = useQueryClient();
  const list = useQuery({
    queryKey: ["schedules", "list"],
    queryFn: () => api.list(),
    refetchInterval: 15000,
    retry: false,
  });
  const editing = search.scheduleView === "new" || search.scheduleView === "edit";
  const profiles = useQuery({
    queryKey: ["schedules", "profiles"],
    queryFn: () => api.profiles(),
    enabled: editing || !!search.schedule,
    staleTime: 30000,
    retry: false,
  });
  const sources = useQuery({
    queryKey: ["schedules", "sources"],
    queryFn: () => api.sources(),
    enabled: editing || !!search.schedule,
    staleTime: 15000,
    retry: false,
  });
  const selected = list.data?.items.find((s) => s.id === search.schedule);
  function view(schedule?: string, scheduleView?: string, run?: string) {
    patch({ schedule, scheduleView, run });
  }
  function saved(value: Schedule) {
    client.setQueryData<{ items: Schedule[] }>(["schedules", "list"], (old) => ({
      items: [...(old?.items ?? []).filter((s) => s.id !== value.id), value],
    }));
    void client.invalidateQueries({ queryKey: ["schedules", "list"] });
    view(value.id);
  }
  if (search.run)
    return (
      <div className="max-w-2xl space-y-4">
        <Button variant="ghost" onClick={() => view(search.schedule)}>
          Back to {search.schedule ? "schedule" : "schedules"}
        </Button>
        <ScheduleRunDetail key={search.run} api={api} id={search.run} />
      </div>
    );
  if (list.isError && !list.data)
    return (
      <div role="alert" className="space-y-3">
        <h2 className="text-heading font-semibold">Schedules unavailable</h2>
        <p>{list.error.message}</p>
        <Button variant="outline" onClick={() => void list.refetch()}>
          Try again
        </Button>
      </div>
    );
  if (list.isPending) return <p role="status">Loading schedules…</p>;
  if (search.schedule && !selected)
    return (
      <div className="space-y-3">
        <p>This schedule is unavailable.</p>
        <Button variant="outline" onClick={() => view()}>
          Back to schedules
        </Button>
      </div>
    );
  if (editing) {
    if (profiles.isError || sources.isError)
      return (
        <div role="alert" className="space-y-2">
          <p>{(profiles.error || sources.error)?.message || "Could not load models and sources."}</p>
          <Button
            variant="outline"
            onClick={() => {
              void profiles.refetch();
              void sources.refetch();
            }}
          >
            Try again
          </Button>
          <Button variant="ghost" onClick={() => view(selected?.id)}>
            Back to schedules
          </Button>
        </div>
      );
    if (!profiles.data || !sources.data) return <p role="status">Loading models and sources…</p>;
    return (
      <div className="max-w-2xl">
        <ScheduleEditor
          key={selected?.id ?? "new"}
          api={api}
          schedule={selected}
          profiles={profiles.data.items}
          defaultProfileId={profiles.data.default_profile_id}
          sources={sources.data.items}
          onSaved={saved}
          onClose={() => view(selected?.id)}
        />
      </div>
    );
  }
  if (selected) {
    const inherited = profiles.data?.items.find((p) => p.id === profiles.data.default_profile_id);
    const modelName = selected.profile_id === "default"
      ? inherited ? `Schedules default · ${inherited.model}` : "Schedules default"
      : profiles.data?.items.find((p) => p.id === selected.profile_id)?.label;
    return (
      <SchedulePage
        key={selected.id}
        api={api}
        schedule={selected}
        modelName={modelName}
        sourceNames={sources.data?.items
          .filter((source) => selected.scope.stream_ids.includes(source.id))
          .map((source) => {
            const accounts = source.accounts.filter((a) => selected.scope.account_ids.includes(a.id));
            return accounts.length
              ? `${source.title} (${accounts.map((a) => a.name).join(", ")})`
              : source.title;
          })}
        onEdit={() => view(selected.id, "edit")}
        onBack={() => view()}
        onRun={(id) => view(selected.id, undefined, id)}
        onUpdated={saved}
      />
    );
  }
  const schedules = (list.data?.items ?? []).filter((s) => !s.archived);
  return (
    <div className="max-w-2xl space-y-7">
      <section aria-labelledby="schedule-list-heading" className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 id="schedule-list-heading" className="text-heading font-semibold">
            Schedules
          </h2>
          <Button onClick={() => view(undefined, "new")}>New schedule</Button>
        </div>
        {schedules.length ? (
          <ul className="divide-y divide-border">
            {schedules.map((s) => (
              <li key={s.id}>
                <button
                  type="button"
                  className="w-full rounded-lg py-3 text-left hover:bg-surface-container-low focus-visible:outline-secondary"
                  onClick={() => view(s.id)}
                >
                  <span className="block break-words text-body font-semibold">{s.name}</span>
                  <span className="block text-caption text-muted-foreground">
                    {s.enabled ? "Active" : "Paused"} · {repeatLabel(s.cron)} · {s.timezone}
                  </span>
                  {s.enabled && s.next_due_at && (
                    <span className="block text-caption">Next {scheduleTime(s.next_due_at, s.timezone)}</span>
                  )}
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-body text-muted-foreground">
            Schedule a prompt to review your sources and open the result in Chat.
          </p>
        )}
      </section>
      <RunHistory api={api} onOpen={(id) => view(undefined, undefined, id)} />
    </div>
  );
}

function SchedulePage({
  api,
  schedule,
  modelName,
  sourceNames,
  onEdit,
  onBack,
  onUpdated,
  onRun,
}: {
  api: SchedulesApi;
  schedule: Schedule;
  modelName?: string;
  sourceNames?: string[];
  onEdit: () => void;
  onBack: () => void;
  onUpdated: (item: Schedule) => void;
  onRun: (id: string) => void;
}) {
  const [key, setKey] = useState<string | null>(null);
  const pause = useMutation({
    mutationFn: () => api.setPaused(schedule.id, schedule.enabled),
    onSuccess: onUpdated,
  });
  const start = useMutation({
    mutationFn: (requestKey: string) => api.runNow(schedule.id, requestKey),
    onSuccess: (run) => {
      setKey(null);
      onRun(run.id);
    },
  });
  const recent = useQuery({
    queryKey: ["schedules", "history", schedule.id, ""],
    queryFn: () => api.history(schedule.id),
    refetchInterval: 5000,
    retry: false,
  });
  const active = recent.data?.items.find(activeRun);
  return (
    <div className="max-w-2xl space-y-6">
      <Button variant="ghost" onClick={onBack}>
        Back to schedules
      </Button>
      <section className="space-y-3">
        <h2 className="break-words text-heading font-semibold">{schedule.name}</h2>
        <p className="text-body-dense">
          {schedule.enabled ? "Active" : "Paused"} · {repeatLabel(schedule.cron)} · {schedule.timezone}
        </p>
        {schedule.enabled && schedule.next_due_at && (
          <p className="text-caption">Next run {scheduleTime(schedule.next_due_at, schedule.timezone)}</p>
        )}
        <dl className="space-y-1 text-caption">
          <div>
            <dt className="inline font-semibold">Model </dt>
            <dd className="inline">{modelName ?? "Saved model profile"}</dd>
          </div>
          <div>
            <dt className="inline font-semibold">Sources </dt>
            <dd className="inline break-words">
              {sourceNames?.join(", ") || `${schedule.scope.stream_ids.length} selected`}
            </dd>
          </div>
          <div>
            <dt className="inline font-semibold">Evidence </dt>
            <dd className="inline">
              {schedule.window === "previous_day" ? "Previous calendar day" : "Previous Monday–Sunday"} ·{" "}
              {schedule.scope.time_basis === "source" ? "Date by source" : schedule.scope.time_basis === "posted"
                ? "Posting date"
                : schedule.scope.time_basis === "received"
                  ? "Email receipt time"
                  : "Capture time"}
            </dd>
          </div>
        </dl>
        <p className="whitespace-pre-wrap break-words rounded-lg border border-border p-3 text-body">
          {schedule.prompt}
        </p>
        <div className="flex flex-wrap gap-2">
          {active ? (
            <Button onClick={() => onRun(active.id)}>View active run</Button>
          ) : (
            <Button
              disabled={start.isPending || recent.isPending}
              onClick={() => {
                const next = key ?? idempotencyKey();
                setKey(next);
                start.mutate(next);
              }}
            >
              {start.isPending ? "Starting…" : "Run now"}
            </Button>
          )}
          <Button variant="outline" onClick={onEdit}>
            Edit
          </Button>
          <Button variant="outline" disabled={pause.isPending} onClick={() => pause.mutate()}>
            {schedule.enabled ? "Pause" : "Resume"}
          </Button>
        </div>
        {!schedule.enabled && (
          <p className="text-caption text-muted-foreground">
            Resume starts at the next scheduled time. You can run it manually while paused.
          </p>
        )}
        {(pause.isError || start.isError) && (
          <p role="alert" className="text-caption text-status-failed">
            {(pause.error ?? start.error)?.message}
          </p>
        )}
      </section>
      <RunHistory api={api} scheduleId={schedule.id} onOpen={onRun} />
    </div>
  );
}

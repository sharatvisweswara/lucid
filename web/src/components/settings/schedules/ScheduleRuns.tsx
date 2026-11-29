import { useState } from "react";
import { Link } from "@tanstack/react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { idempotencyKey } from "@/data/requestKey";
import { Button } from "@/components/ui/button";
import { activeRun, type ScheduleRun, type SchedulesApi } from "@/data/schedules";
import { scheduleTime } from "./recurrence";

const descriptions: Record<ScheduleRun["status"], string> = {
  queued: "Queued",
  running: "Running",
  succeeded: "Completed",
  failed: "Failed",
  interrupted: "Interrupted",
  cancelled: "Cancelled",
  skipped: "Skipped",
};
const triggers: Record<ScheduleRun["trigger"], string> = {
  test: "Test",
  manual: "Manual",
  scheduled: "Scheduled",
};
function resultLabel(run: ScheduleRun) {
  if (run.status === "succeeded" && run.coverage?.partial === true) return "Completed · Partial coverage";
  if (run.status === "succeeded" && run.coverage?.eligible_count === 0) return "No matching records";
  return descriptions[run.status];
}
function reason(code: string) {
  const reasons: Record<string, string> = {
    model_tool_request_rejected: "The model endpoint rejected this tool-calling request. Check its support for Chat Completions tools.",
    evidence_budget_exceeded: "This conversation reached its saved evidence limit. Use a new run with a narrower question.",
    tool_call_limit: "The model exhausted its read-operation limit before it could finish.",
    model_did_not_read_sources: "This model did not use Lucid’s read tools. Choose a model that supports tool calls.",
    evidence_scope_changed: "A source, account, or previously read record changed. Start a new run to use the current library.",
    invalid_model_citation: "The model cited evidence it did not read. Review or retry the run.",
    missing_model_citations: "The model returned findings without citing the records it read.",
    model_unavailable: "The chosen model is unavailable. Check its backend configuration.",
    profile_unavailable: "The selected model profile is unavailable.",
    provider_timeout: "The model timed out.",
    provider_unavailable: "Could not reach the model endpoint.",
    outcome_unknown:
      "The model may have processed the previous request. Retrying may use additional model resources.",
  };
  return reasons[code] ?? code.replaceAll("_", " ");
}

export function ScheduleRunDetail({
  api,
  id,
  initial,
}: {
  api: SchedulesApi;
  id: string;
  initial?: ScheduleRun;
}) {
  const client = useQueryClient();
  const [retryKey, setRetryKey] = useState<string | null>(null);
  const query = useQuery({
    queryKey: ["schedules", "run", id],
    queryFn: () => api.run(id),
    initialData: initial,
    staleTime: 0,
    refetchInterval: (q) => (activeRun(q.state.data) ? 2500 : false),
    retry: false,
  });
  const action = useMutation({
    mutationFn: ({ command, key }: { command: "cancel" | "retry"; key?: string }) =>
      command === "cancel" ? api.cancel(id) : api.retry(id, key!),
    onSuccess: (value) => {
      client.setQueryData(["schedules", "run", id], value);
      setRetryKey(null);
      void client.invalidateQueries({ queryKey: ["schedules", "run", id] });
      void client.invalidateQueries({ queryKey: ["schedules", "history"] });
    },
  });
  if (!query.data)
    return (
      <p role={query.isError ? "alert" : "status"}>{query.isError ? query.error.message : "Loading run…"}</p>
    );
  const run = query.data;
  const coverage = run.coverage || {};
  const counts = [
    ["Eligible records", coverage.eligible_count],
    ["Records reviewed", coverage.reviewed_count],
    ["Read operations", coverage.tool_calls],
    ["Missed occurrences", coverage.skipped_count],
    ["Stale sources", coverage.stale_sources],
    ["Sources with incomplete history", coverage.incomplete_sources],
    ["Unknown email receipt times", coverage.unknown_received_time],
    ["Records omitted", coverage.omitted_count],
    ["Possible duplicate pairs", coverage.duplicate_candidates],
  ] as const;
  return (
    <section
      aria-label="Run details"
      className="space-y-3 rounded-xl border border-outline-variant bg-surface-container-low p-4"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="min-w-0 break-words font-semibold">{run.name}</h3>
        <span role="status" className="font-semibold text-caption">
          {resultLabel(run)}
        </span>
      </div>
      <dl className="grid gap-x-4 gap-y-2 text-caption sm:grid-cols-2">
        <div>
          <dt className="text-muted-foreground">{triggers[run.trigger]} run</dt>
          <dd>{scheduleTime(run.scheduled_for, run.timezone)}</dd>
        </div>
        <div>
          <dt className="text-muted-foreground">Evidence window · {run.timezone}</dt>
          <dd>
            {scheduleTime(run.window_start, run.timezone)} – {scheduleTime(run.window_end, run.timezone)}{" "}
            (exclusive)
          </dd>
        </div>
        <div>
          <dt className="text-muted-foreground">Model profile</dt>
          <dd className="break-words">{run.model_label || run.model || "Saved profile"}</dd>
        </div>
        <div>
          <dt className="text-muted-foreground">Attempt</dt>
          <dd>{run.attempt}</dd>
        </div>
        {counts.map(([name, value], i) =>
          typeof value === "number" && (i < 3 || value > 0) ? (
            <div key={name}>
              <dt className="text-muted-foreground">{name}</dt>
              <dd>{value}</dd>
            </div>
          ) : null,
        )}
      </dl>
      {!!run.attempts?.length && (
        <details className="text-caption">
          <summary className="w-fit cursor-pointer rounded py-1 font-semibold focus-visible:outline-secondary">
            Attempt history
          </summary>
          <ol className="mt-1 space-y-2 border-l border-border pl-3">
            {run.attempts.map((attempt) => (
              <li key={attempt.number}>
                <p className="font-semibold">
                  Attempt {attempt.number} ·{" "}
                  {descriptions[attempt.status as ScheduleRun["status"]] ?? attempt.status}
                </p>
                <p>Queued {scheduleTime(attempt.created_at, run.timezone)}</p>
                {attempt.started_at && <p>Started {scheduleTime(attempt.started_at, run.timezone)}</p>}
                {attempt.finished_at && <p>Finished {scheduleTime(attempt.finished_at, run.timezone)}</p>}
                {attempt.error_code && <p className="text-status-failed">{reason(attempt.error_code)}</p>}
              </li>
            ))}
          </ol>
        </details>
      )}
      {coverage.hosted_nonfinancial_only === true && (
        <p className="text-caption">Hosted runs can use eligible nonfinancial sources. Choose a local model for a run that needs private financial records.</p>
      )}
      {coverage.partial === true && (
        <p className="text-caption">
          Coverage is incomplete. Findings apply only to the records reviewed.{" "}
          <Link to="/settings" search={{ tab: "sources" }} className="text-secondary underline">
            Source settings
          </Link>
        </p>
      )}
      {typeof coverage.first_due_at === "string" && typeof coverage.last_due_at === "string" && (
        <p className="text-caption">
          Skipped from {scheduleTime(coverage.first_due_at, run.timezone)} through{" "}
          {scheduleTime(coverage.last_due_at, run.timezone)}.
        </p>
      )}
      {run.status === "queued" && <p className="text-caption">Waiting for the scheduled AI worker.</p>}
      {run.status === "running" && (
        <p className="text-caption">The worker is preparing evidence or generating the answer.</p>
      )}
      {run.error_code && <p className="text-caption text-status-failed">{reason(run.error_code)}</p>}
      {run.status === "interrupted" && run.error_code !== "outcome_unknown" && (
        <p className="text-caption">
          The previous request may have reached the model. Retrying can use additional resources.
        </p>
      )}
      {query.isError && (
        <p role="alert" className="text-caption">
          Could not refresh this run. Showing its last known state.
        </p>
      )}
      {action.isError && (
        <p role="alert" className="text-caption text-status-failed">
          {action.error.message}
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        {run.status === "succeeded" && run.conversation_id && (
          <Button asChild>
            <Link to="/intelligence" search={{ mode: "chat", session: run.conversation_id }}>
              Open chat
            </Link>
          </Button>
        )}
        {["failed", "interrupted", "cancelled"].includes(run.status) && (
          <Button
            type="button"
            variant="outline"
            disabled={action.isPending}
            onClick={() => {
              const key = retryKey ?? idempotencyKey();
              setRetryKey(key);
              action.mutate({ command: "retry", key });
            }}
          >
            Retry run
          </Button>
        )}
        {activeRun(run) && (
          <Button
            type="button"
            variant="outline"
            disabled={action.isPending}
            onClick={() => action.mutate({ command: "cancel" })}
          >
            Cancel run
          </Button>
        )}
      </div>
    </section>
  );
}

export function RunHistory({
  api,
  scheduleId,
  onOpen,
}: {
  api: SchedulesApi;
  scheduleId?: string;
  onOpen: (id: string) => void;
}) {
  const [cursors, setCursors] = useState<string[]>([]);
  const before = cursors.at(-1);
  const query = useQuery({
    queryKey: ["schedules", "history", scheduleId ?? "", before ?? ""],
    queryFn: () => api.history(scheduleId, before),
    retry: false,
    refetchInterval: before ? false : 5000,
  });
  return (
    <section aria-label="Run history" className="space-y-3">
      <h3 className="text-body font-semibold">Run history</h3>
      {query.isError && (
        <p role="alert" className="text-caption">
          {query.error.message}{" "}
          <button type="button" className="underline" onClick={() => void query.refetch()}>
            Refresh history
          </button>
        </p>
      )}
      {query.isPending ? (
        <p role="status" className="text-caption">
          Loading runs…
        </p>
      ) : query.data?.items.length ? (
        <ul className="divide-y divide-border">
          {query.data.items.map((r) => (
            <li key={r.id} className="flex flex-wrap items-center justify-between gap-2 py-3">
              <div className="min-w-0">
                <p className="break-words text-body-dense font-medium">{r.name}</p>
                <p className="text-caption text-muted-foreground">
                  {triggers[r.trigger]} · {scheduleTime(r.scheduled_for, r.timezone)} · {resultLabel(r)}
                </p>
              </div>
              <Button type="button" size="sm" variant="outline" onClick={() => onOpen(r.id)}>
                View run
              </Button>
            </li>
          ))}
        </ul>
      ) : (
        query.data && <p className="text-caption text-muted-foreground">No runs yet.</p>
      )}
      {(before || query.data?.next_cursor) && (
        <div className="flex gap-2">
          {before && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setCursors((prior) => prior.slice(0, -1))}
            >
              Newer runs
            </Button>
          )}
          {query.data?.next_cursor && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setCursors((prior) => [...prior, query.data!.next_cursor!])}
            >
              Older runs
            </Button>
          )}
        </div>
      )}
    </section>
  );
}

export type ScheduleBasis = "captured" | "received" | "posted" | "source";
export interface ScheduleDefinition {
  name: string;
  prompt: string;
  cron: string;
  timezone: string;
  profile_id: string;
  scope: { stream_ids: string[]; account_ids: string[]; time_basis: ScheduleBasis };
  window: "previous_day" | "previous_week";
  allow_hosted: boolean;
}
export interface Schedule extends ScheduleDefinition {
  id: string;
  revision: number;
  enabled: boolean;
  archived: boolean;
  next_due_at: string | null;
}
export interface ScheduleProfile {
  tier?: "small" | "medium" | "large" | null;
  current_only?: boolean;
  role?: "general" | "decision" | "extraction" | "legacy";
  provider?: import("./modelSettings").ModelProviderId;
  id: string;
  label: string;
  model: string;
  local: boolean;
  available: boolean;
  status?: string;
  message?: string | null;
}
export interface ScheduleSource {
  id: string;
  title: string;
  kind: string;
  enabled: boolean;
  local_only: boolean;
  last_success_at: string | null;
  accounts: { id: string; name: string }[];
}
export interface ScheduleRun {
  id: string;
  schedule_id: string | null;
  name: string;
  trigger: "scheduled" | "manual" | "test";
  status: "queued" | "running" | "succeeded" | "failed" | "interrupted" | "skipped" | "cancelled";
  model_label?: string;
  model?: string;
  scheduled_for: string;
  window_start: string;
  window_end: string;
  timezone: string;
  profile_id: string;
  conversation_id: string | null;
  turn_id: string | null;
  assistant_message_id: string | null;
  coverage: Record<string, unknown>;
  error_code: string | null;
  attempt: number;
  attempts?: {
    number: number;
    status: string;
    error_code: string | null;
    created_at: string;
    started_at: string | null;
    dispatched_at: string | null;
    finished_at: string | null;
  }[];
  created_at: string;
}
export function activeRun(run?: ScheduleRun) {
  return run?.status === "queued" || run?.status === "running";
}

type Items<T> = { items: T[] };
type Request = <T>(path: string, init?: RequestInit) => Promise<T>;

export function createSchedulesApi(request: Request) {
  function post<T>(path: string, body?: unknown, key?: string): Promise<T> {
    return request<T>(path, {
      method: "POST",
      ...(body !== undefined && { body: JSON.stringify(body) }),
      ...(key && { headers: { "Idempotency-Key": key } }),
    });
  }
  return {
    list: () => request<Items<Schedule>>("/schedules"),
    profiles: () => request<Items<ScheduleProfile> & {default_profile_id?: string | null}>("/schedules/profiles"),
    sources: () => request<Items<ScheduleSource>>("/schedules/sources"),
    preview: (cron: string, timezone: string) =>
      post<{ occurrences: string[] }>("/schedules/preview", { cron, timezone }),
    create: (draft: ScheduleDefinition) => post<Schedule>("/schedules", draft),
    update: (schedule: Schedule, draft: ScheduleDefinition) =>
      request<Schedule>(`/schedules/${schedule.id}`, {
        method: "PUT",
        headers: { "If-Match": String(schedule.revision) },
        body: JSON.stringify(draft),
      }),
    setPaused: (id: string, paused: boolean) =>
      post<Schedule>(`/schedules/${id}/${paused ? "pause" : "resume"}`),
    test: (draft: ScheduleDefinition, key: string) => post<ScheduleRun>("/schedules/test", draft, key),
    runNow: (id: string, key: string) => post<ScheduleRun>(`/schedules/${id}/run`, undefined, key),
    retry: (id: string, key: string) => post<ScheduleRun>(`/schedules/runs/${id}/retry`, undefined, key),
    cancel: (id: string) => post<ScheduleRun>(`/schedules/runs/${id}/cancel`),
    run: (id: string) => request<ScheduleRun>(`/schedules/runs/${id}`),
    history: (scheduleId?: string, before?: string | null) => {
      const params = new URLSearchParams({ limit: "20" });
      if (scheduleId) params.set("schedule_id", scheduleId);
      if (before) params.set("before", before);
      return request<Items<ScheduleRun> & { next_cursor: string | null }>(`/schedules/runs?${params}`);
    },
  };
}
export type SchedulesApi = ReturnType<typeof createSchedulesApi>;

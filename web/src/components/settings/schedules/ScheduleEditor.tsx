import { profileName, profileStatus } from "@/data/modelSettings";
import { useEffect, useId, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { idempotencyKey } from "@/data/requestKey";
import { Button } from "@/components/ui/button";
import type {
  Schedule,
  ScheduleBasis,
  ScheduleDefinition,
  ScheduleProfile,
  ScheduleRun,
  ScheduleSource,
  SchedulesApi,
} from "@/data/schedules";
import { makeCron, readCron, scheduleTime, weekdays, type Frequency, type Recurrence } from "./recurrence";
import { ScheduleRunDetail } from "./ScheduleRuns";

const input =
  "mt-1 block min-h-10 w-full min-w-0 rounded-lg border border-outline-variant bg-surface px-3 py-2 text-body text-on-surface focus:outline-secondary";
const label = "block min-w-0 text-caption font-semibold text-on-surface";
const muted = "text-caption text-muted-foreground";
const zones = [...new Set(["UTC", ...(Intl.supportedValuesOf?.("timeZone") ?? [])])];
const examples = {
  email: {
    name: "Morning email brief",
    prompt:
      "Summarize email received yesterday in my captured mailboxes. Group decisions, deadlines and unanswered questions. Cite each message.",
    cron: "0 7 * * *",
    window: "previous_day",
    basis: "received",
  },
  receipts: {
    name: "Receipts and bank postings",
    prompt: "Compare receipts in the selected mailboxes with posted transactions from the selected accounts. Cite both sides of each likely match and explain any unresolved differences.",
    cron: "0 8 * * 1", window: "previous_week", basis: "source",
  },
  finance: {
    name: "Transactions to review",
    prompt:
      "Flag possible duplicate posted transactions on the same selected account with matching currency, amount and merchant within two days. Cite both records and explain other possible explanations.",
    cron: "0 8 * * 1",
    window: "previous_week",
    basis: "posted",
  },
} as const;

function toggleId(ids: string[], id: string) {
  return ids.includes(id) ? ids.filter((item) => item !== id) : [...ids, id];
}

function supportsBasis(source: ScheduleSource, basis: ScheduleBasis) {
  if (basis === "source") return true;
  return basis === "captured"
    ? source.kind !== "plaid"
    : basis === "received"
      ? source.kind === "email"
      : source.kind === "plaid";
}

function blank(profileId: string): ScheduleDefinition {
  return {
    name: "",
    prompt: "",
    cron: "0 7 * * *",
    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC",
    profile_id: profileId,
    scope: { stream_ids: [], account_ids: [], time_basis: "captured" },
    window: "previous_day",
    allow_hosted: false,
  };
}

function definition(schedule: Schedule): ScheduleDefinition {
  const { name, prompt, cron, timezone, profile_id, scope, window, allow_hosted } = schedule;
  return { name, prompt, cron, timezone, profile_id, scope, window, allow_hosted };
}

interface Props {
  api: SchedulesApi;
  schedule?: Schedule;
  sources: ScheduleSource[];
  profiles: ScheduleProfile[];
  defaultProfileId?: string | null;
  onSaved: (value: Schedule) => void;
  onClose: () => void;
}

export function ScheduleEditor({ api, schedule, sources, profiles, defaultProfileId, onSaved, onClose }: Props) {
  const [original] = useState(schedule);
  const [draft, setDraft] = useState(() =>
    original ? definition(original) : blank(defaultProfileId !== undefined ? "default" : profiles.find((p) => p.available && p.local)?.id ?? ""),
  );
  const [rule, setRule] = useState(() => readCron(draft.cron));
  const [testRun, setTestRun] = useState<ScheduleRun | null>(null);
  const [testRequest, setTestRequest] = useState<{ fingerprint: string; key: string } | null>(null);
  const [previewPair, setPreviewPair] = useState([draft.cron, draft.timezone]);
  const prefix = useId();
  const selectedSources = sources.filter((s) => draft.scope.stream_ids.includes(s.id));
  const eligibleSources = sources.filter((s) => supportsBasis(s, draft.scope.time_basis));
  const requiresLocal = selectedSources.some(
    (s) => s.local_only || s.kind === "plaid" || s.kind === "privacy",
  );
  const inherited = draft.profile_id === "default";
  const defaultProfile = profiles.find((p) => p.id === defaultProfileId);
  const chosenProfile = inherited ? defaultProfile : profiles.find((p) => p.id === draft.profile_id);
  const profileAllowed =
    chosenProfile?.available && (chosenProfile.local || (!requiresLocal && draft.allow_hosted));
  const allAccountsSelected =
    selectedSources.filter((s) => s.kind === "plaid").every((s) => s.accounts.some((a) => draft.scope.account_ids.includes(a.id)));
  const allSourcesAvailable =
    selectedSources.length === draft.scope.stream_ids.length &&
    selectedSources.every((s) => supportsBasis(s, draft.scope.time_basis));
  useEffect(() => {
    const timer = setTimeout(() => setPreviewPair([draft.cron, draft.timezone.trim()]), 260);
    return () => clearTimeout(timer);
  }, [draft.cron, draft.timezone]);
  const [cron, zone] = previewPair;
  const preview = useQuery({
    queryKey: ["schedules", "preview", cron, zone],
    queryFn: () => api.preview(cron, zone),
    enabled: !!(cron && zone),
    retry: false,
    staleTime: 15000,
  });
  const previewCurrent =
    !!draft.cron && !!draft.timezone.trim() && cron === draft.cron && zone === draft.timezone.trim();
  const valid = !!(
    draft.name.trim() &&
    draft.prompt.trim() &&
    profileAllowed &&
    selectedSources.length &&
    allSourcesAvailable &&
    allAccountsSelected &&
    previewCurrent &&
    preview.data?.occurrences.length &&
    !preview.isError
  );
  const save = useMutation({
    mutationFn: (value: ScheduleDefinition) => (original ? api.update(original, value) : api.create(value)),
    onSuccess: onSaved,
  });
  const test = useMutation({
    mutationFn: ({ value, key }: { value: ScheduleDefinition; key: string }) => api.test(value, key),
    onSuccess: (run) => {
      setTestRun(run);
      setTestRequest(null);
    },
  });
  const busy = test.isPending || save.isPending;
  function change<K extends keyof ScheduleDefinition>(key: K, value: ScheduleDefinition[K]) {
    setDraft((prior) => ({ ...prior, [key]: value }));
  }
  function setRuleField(value: Recurrence) {
    setRule(value);
    change("cron", makeCron(value));
  }
  function setBasis(basis: ScheduleBasis) {
    const remaining = selectedSources.filter((s) => supportsBasis(s, basis));
    change("scope", {
      time_basis: basis,
      stream_ids: remaining.map((s) => s.id),
      account_ids:
        (basis === "posted" || basis === "source")
          ? draft.scope.account_ids.filter((id) => remaining.some((s) => s.accounts.some((a) => a.id === id)))
          : [],
    });
  }
  function toggleSource(source: ScheduleSource) {
    const stream_ids = toggleId(draft.scope.stream_ids, source.id);
    const allowed = sources
      .filter((s) => stream_ids.includes(s.id))
      .flatMap((s) => s.accounts.map((a) => a.id));
    setDraft((prior) => ({
      ...prior,
      allow_hosted: source.local_only ? false : prior.allow_hosted,
      scope: {
        ...prior.scope,
        stream_ids,
        account_ids: prior.scope.account_ids.filter((id) => allowed.includes(id)),
      },
    }));
  }
  function applyExample(key: keyof typeof examples) {
    const example = examples[key];
    const compatible = sources.filter((s) => supportsBasis(s, example.basis));
    setDraft((prior) => ({
      ...prior,
      name: example.name,
      prompt: example.prompt,
      cron: example.cron,
      window: example.window,
      allow_hosted: false,
      scope: {
        time_basis: example.basis,
        stream_ids: compatible.length === 1 ? [compatible[0].id] : [],
        account_ids: [],
      },
    }));
    setRule(readCron(example.cron));
  }
  function payload(): ScheduleDefinition {
    return {
      ...draft,
      name: draft.name.trim(),
      prompt: draft.prompt.trim(),
      timezone: draft.timezone.trim(),
      allow_hosted: !!chosenProfile && !chosenProfile.local && draft.allow_hosted,
    };
  }
  function testDraft() {
    if (!valid || busy) return;
    const value = payload();
    const fingerprint = JSON.stringify(value);
    const key = testRequest?.fingerprint === fingerprint ? testRequest.key : idempotencyKey();
    setTestRequest({ fingerprint, key });
    test.mutate({ value, key });
  }

  return (
    <section aria-label={schedule ? "Edit schedule" : "New schedule"} className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-heading font-semibold">{schedule ? "Edit schedule" : "New schedule"}</h2>
        <Button type="button" variant="ghost" onClick={onClose} disabled={busy}>
          Back to schedules
        </Button>
      </div>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          if (valid && !busy) save.mutate(payload());
        }}
        className="space-y-6"
      >
        {!schedule && (
          <div className="flex flex-wrap items-center gap-2">
            <span className={muted}>Start from an example</span>
            <Button type="button" size="sm" variant="outline" onClick={() => applyExample("email")}>
              Morning email brief
            </Button>
            <Button type="button" size="sm" variant="outline" onClick={() => applyExample("finance")}>
              Transactions to review
            </Button>
            <Button type="button" size="sm" variant="outline" onClick={() => applyExample("receipts")}>Compare receipts and postings</Button>
          </div>
        )}
        <label className={label}>
          Name
          <input
            className={input}
            autoComplete="off"
            maxLength={120}
            required
            value={draft.name}
            onChange={(e) => change("name", e.target.value)}
          />
        </label>
        <label className={label}>
          Prompt
          <textarea
            className={input}
            rows={4}
            maxLength={8000}
            required
            value={draft.prompt}
            onChange={(e) => change("prompt", e.target.value)}
          />
        </label>
        <fieldset className="space-y-3">
          <legend className="text-body font-semibold">Evidence</legend>
          <div className="grid gap-3 md:grid-cols-2">
            <label className={label}>
              Window
              <select
                className={input}
                value={draft.window}
                onChange={(e) => change("window", e.target.value as ScheduleDefinition["window"])}
              >
                <option value="previous_day">Previous calendar day</option>
                <option value="previous_week">Previous Monday–Sunday</option>
              </select>
            </label>
            <label className={label}>
              Date used
              <select
                className={input}
                value={draft.scope.time_basis}
                onChange={(e) => setBasis(e.target.value as ScheduleBasis)}
              >
                <option value="captured">Captured by Lucid</option>
                <option value="received">Email received</option>
                <option value="posted">Transaction posted</option>
                <option value="source">Date by source · combine sources</option>
              </select>
            </label>
          </div>
          <fieldset className="space-y-1.5">
            <legend className={label}>Sources</legend>
            {!eligibleSources.length && <p className={muted}>No connected sources match this date type.</p>}
            {eligibleSources.map((s) => (
              <div key={s.id} className="rounded-lg border border-border px-3 py-1">
                <label className="flex min-h-10 items-center gap-2.5 text-body">
                  <input
                    type="checkbox"
                    checked={draft.scope.stream_ids.includes(s.id)}
                    onChange={() => toggleSource(s)}
                  />
                  <span className="min-w-0 break-words">
                    {s.title}
                    {!s.enabled && <small className="ml-2 text-muted-foreground">Sync paused</small>}
                  </span>
                </label>
                {s.kind === "plaid" && draft.scope.stream_ids.includes(s.id) && (
                  <fieldset className="mb-2 ml-5 border-l border-border pl-3">
                    <legend className={muted}>Accounts at {s.title}</legend>
                    {s.accounts.length ? (
                      s.accounts.map((a) => (
                        <label key={a.id} className="flex min-h-9 items-center gap-2 text-body-dense">
                          <input
                            type="checkbox"
                            checked={draft.scope.account_ids.includes(a.id)}
                            onChange={() =>
                              change("scope", {
                                ...draft.scope,
                                account_ids: toggleId(draft.scope.account_ids, a.id),
                              })
                            }
                          />
                          {a.name}
                        </label>
                      ))
                    ) : (
                      <p className={muted}>No accounts available.</p>
                    )}
                  </fieldset>
                )}
              </div>
            ))}
            {!allSourcesAvailable && (
              <p role="alert" className={muted}>
                An original source is unavailable.{" "}
                <button type="button" className="underline" onClick={() => setBasis(draft.scope.time_basis)}>
                  Remove unavailable sources
                </button>
              </p>
            )}
            <p className={muted}>
              {draft.scope.time_basis === "source" ? "Email uses verified receipt time, bank transactions use posting date, and other sources use capture time. Select the bank accounts Lucid may read." : draft.scope.time_basis === "posted"
                ? "Choose at least one imported account at each selected bank."
                : "Only records already captured in Lucid are included."}
            </p>
          </fieldset>
        </fieldset>
        <fieldset className="space-y-2">
          <legend className="text-body font-semibold">Model</legend>
          <label className={label}>
            Model profile
            <select
              className={input}
              required
              value={draft.profile_id}
              onChange={(e) => {
                setDraft((prior) => ({ ...prior, profile_id: e.target.value, allow_hosted: false }));
              }}
            >
              <option value="">Choose a model</option>
              {defaultProfileId !== undefined && <option value="default" disabled={!defaultProfile?.available || (requiresLocal && !defaultProfile.local)}>
                Use schedules default{defaultProfile ? " · " + (defaultProfile.provider ? profileName({...defaultProfile,provider:defaultProfile.provider}) : defaultProfile.model) : " · Unavailable"}
              </option>}
              {draft.profile_id && !inherited && !chosenProfile && (
                <option value={draft.profile_id} disabled>
                  Previous profile unavailable
                </option>
              )}
              {profiles.filter((p) => (!p.current_only && (p.role ?? "general") === "general") || p.id === draft.profile_id).map((p) => (
                <option key={p.id} value={p.id} disabled={!p.available || p.current_only || (p.role ?? "general") !== "general" || (requiresLocal && !p.local)}>
                  {p.current_only && "Current · "}{p.provider ? profileName({...p,provider:p.provider}) : p.label + " · " + p.model + (p.local ? " · Local" : " · Hosted")}
                  {!p.available
                    ? " · " + profileStatus(p.status ?? "")
                    : requiresLocal && !p.local
                      ? " · Local model required"
                      : ""}
                </option>
              ))}
            </select>
          </label>
          {inherited && <p className={muted}>Each new run uses the current schedules default. Existing runs keep their chosen model.</p>}
          {requiresLocal && <p className={muted}>These sources require a local model.</p>}
          {!profiles.some((p) => p.available && (!requiresLocal || p.local)) && (
            <p role="status" className={muted}>
              No eligible model is available. Check your backend model configuration.
            </p>
          )}
          {chosenProfile && !chosenProfile.available && (
            <p className={muted}>
              {chosenProfile.message ||
                (chosenProfile.status === "missing"
                  ? "The endpoint does not advertise this model."
                  : chosenProfile.status === "unreachable"
                    ? "The model endpoint could not be reached."
                    : "The chosen model is unavailable.")}
            </p>
          )}
          {chosenProfile && !chosenProfile.local && !requiresLocal && (
            <label className="flex items-start gap-2 text-caption">
              <input
                type="checkbox"
                className="mt-1"
                checked={draft.allow_hosted}
                onChange={(e) => change("allow_hosted", e.target.checked)}
              />
              Allow this hosted model to receive my prompt and selected source excerpts.
            </label>
          )}
        </fieldset>
        <fieldset className="space-y-3">
          <legend className="text-body font-semibold">Recurrence</legend>
          <div className="grid gap-3 sm:grid-cols-2">
            <label className={label}>
              Repeat
              <select
                className={input}
                value={rule.frequency}
                onChange={(e) => {
                  const frequency = e.target.value as Frequency;
                  setRuleField({
                    ...rule,
                    frequency,
                    custom: frequency === "custom" ? makeCron(rule) : rule.custom,
                  });
                }}
              >
                <option value="daily">Daily</option>
                <option value="weekdays">Weekdays</option>
                <option value="weekly">Weekly</option>
                <option value="custom">Custom cron</option>
              </select>
            </label>
            {rule.frequency !== "custom" && (
              <label className={label}>
                Time
                <input
                  type="time"
                  required
                  className={input}
                  value={rule.time}
                  onChange={(e) => setRuleField({ ...rule, time: e.target.value })}
                />
              </label>
            )}
            {rule.frequency === "weekly" && (
              <label className={label}>
                Day
                <select
                  className={input}
                  value={rule.weekday}
                  onChange={(e) => setRuleField({ ...rule, weekday: e.target.value })}
                >
                  {weekdays.map((d, i) => (
                    <option key={d} value={String(i)}>
                      {d}
                    </option>
                  ))}
                </select>
              </label>
            )}
            {rule.frequency === "custom" && (
              <label className={label}>
                Cron expression
                <input
                  className={input}
                  aria-describedby={prefix + "-cron"}
                  value={rule.custom}
                  onChange={(e) => setRuleField({ ...rule, custom: e.target.value })}
                />
                <span id={prefix + "-cron"} className={muted}>
                  Minute, hour, day of month, month, weekday.
                </span>
              </label>
            )}
            <label className={label}>
              Time zone
              <input
                list={prefix + "-zones"}
                autoComplete="off"
                required
                className={input}
                value={draft.timezone}
                onChange={(e) => change("timezone", e.target.value)}
              />
              <datalist id={prefix + "-zones"}>
                {zones.map((z) => (
                  <option key={z} value={z} />
                ))}
              </datalist>
            </label>
          </div>
          <div aria-live="polite" className="border-l-2 border-secondary/60 pl-3 text-caption">
            <p className="font-semibold">Next three occurrences</p>
            {previewCurrent && preview.isError ? (
              <p>{preview.error.message || "Check the cron expression and time zone."}</p>
            ) : previewCurrent && preview.data?.occurrences.length ? (
              <ul>
                {preview.data.occurrences.map((date) => (
                  <li key={date}>
                    <time dateTime={date}>{scheduleTime(date, zone)}</time>
                  </li>
                ))}
              </ul>
            ) : (
              <p>Enter a valid recurrence and time zone to see the preview.</p>
            )}
          </div>
          <p className={muted}>
            Clock changes skip a missing local time. A repeated time runs once, at its first occurrence.
          </p>
        </fieldset>
        <p className={muted}>
          Test run uses this prompt and model once. Saving applies the schedule to future occurrences.
        </p>
        {(test.isError || save.isError) && (
          <p role="alert" className="text-caption text-status-failed">
            {(test.error ?? save.error)?.message}
          </p>
        )}
        <div className="flex flex-wrap gap-2">
          <Button type="submit" disabled={!valid || busy}>
            {save.isPending ? "Saving…" : "Save schedule"}
          </Button>
          <Button type="button" variant="outline" onClick={testDraft} disabled={!valid || busy}>
            {test.isPending ? "Starting…" : "Test run"}
          </Button>
        </div>
      </form>
      {testRun && <ScheduleRunDetail key={testRun.id} api={api} id={testRun.id} initial={testRun} />}
    </section>
  );
}

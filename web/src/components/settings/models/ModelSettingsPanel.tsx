import { useId, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { dataClient } from "@/data";
import { profileName, providerNames, type ModelProfile, type ModelSettings, type ModelSettingsApi, type ModelSettingsUpdate, type ModelRoleDefault, type SpecialistRole } from "@/data/modelSettings";
import { ModelOptions } from "./ModelOptions";

const control = "mt-1 block min-h-10 w-full min-w-0 max-w-full rounded-lg border border-outline-variant bg-surface px-3 py-2 text-body-dense text-on-surface focus-visible:outline-secondary";
const caption = "text-caption text-muted-foreground";
const heading = "font-label text-body font-semibold";
function display(profiles: ModelProfile[], id: string | null | undefined) {
  const found = profiles.find((p) => p.id === id);
  return found ? profileName(found) : id ? "Saved model unavailable" : "No model configured";
}
function settingsUpdate(data: ModelSettings, pending: ModelSettingsUpdate) {
  const result: ModelSettingsUpdate = { revision: pending.revision };
  const storedGlobal = data.global_overridden ? data.global_profile_id : null;
  if (pending.global_profile_id !== undefined && pending.global_profile_id !== storedGlobal) result.global_profile_id = pending.global_profile_id;
  for (const [id, value] of Object.entries(pending.overrides ?? {})) {
    const step = data.steps.find((s) => s.id === id);
    if (step && step.profile_id !== value) (result.overrides ??= {})[id] = value;
  }
  for (const role of data.roles ?? []) {
    const value = pending.role_defaults?.[role.id];
    if (value !== undefined && value !== role.profile_id) (result.role_defaults ??= {})[role.id] = value;
  }
  return result;
}

export function ModelSettingsPanel() {
  return dataClient.modelSettings ? <ConnectedSettings api={dataClient.modelSettings} /> :
    <section><h2 className="text-heading font-semibold">Models &amp; providers</h2>
      <p className="mt-2 text-body">Connect a backend in Settings to choose its models.</p></section>;
}

function ConnectedSettings({ api }: { api: ModelSettingsApi }) {
  const query = useQuery({ queryKey: ["model-settings"], queryFn: () => api.read(), retry: false, staleTime: 30000 });
  const client = useQueryClient();
  const [pending, setPending] = useState<ModelSettingsUpdate | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [hostedApproved, setHostedApproved] = useState(false);
  const id = useId();
  const save = useMutation({ mutationFn: api.save, onSuccess: (next) => {
    client.setQueryData(["model-settings"], next);
    void client.invalidateQueries({ queryKey:["schedules","profiles"] });
    setPending(null); setHostedApproved(false);
  } });
  if (!query.data) return <section className="space-y-3">
    <h2 className="text-heading font-semibold">Models &amp; providers</h2>
    {query.isError ? <><p role="alert">Could not load model settings. {query.error.message}</p><Button variant="outline" onClick={() => void query.refetch()}>Try again</Button></>
      : <p role="status">Loading providers and models…</p>}</section>;
  const data = query.data;
  const storedGlobal = data.global_overridden ? data.global_profile_id : null;
  const choice = pending?.global_profile_id !== undefined ? pending.global_profile_id : storedGlobal;
  const effectiveGlobal = choice ?? data.global_operator_profile_id ?? (!data.global_overridden ? data.global_profile_id : null);
  const changes = pending ? settingsUpdate(data,pending) : null;
  const dirty = !!changes && (changes.global_profile_id !== undefined || !!changes.overrides || !!changes.role_defaults);
  const stale = !!pending && (pending.revision !== data.revision || (save.error as {status?:number} | null)?.status === 409);
  const roleChoice = (role: ModelRoleDefault) => {
    const next = pending?.role_defaults?.[role.id];
    return next === undefined ? role.profile_id : next;
  };
  const effectiveStep = (step: ModelSettings["steps"][number], selected: string | null) => {
    const role = data.roles?.find((entry) => entry.id === step.role);
    const inactive = step.inactive_override && selected === step.profile_id;
    if (selected && !inactive) return selected;
    if (role) return roleChoice(role) ?? role.operator_profile_id;
    if (choice && step.eligible_profile_ids.includes(choice)) return choice;
    if (choice && step.native) return step.operator_profile_id ?? step.effective_profile_id;
    if (choice) return null;
    return step.operator_profile_id ?? step.effective_profile_id;
  };
  const changedIds = [changes?.global_profile_id === null ? effectiveGlobal : changes?.global_profile_id];
  for (const step of data.steps) {
    const override = changes?.overrides && step.id in changes.overrides ? changes.overrides[step.id] : step.profile_id;
    const effective = effectiveStep(step, override);
    if (effective !== step.effective_profile_id) changedIds.push(effective);
  }
  const needsHosted = changedIds.some((value) => data.profiles.some((profile) => profile.id === value && !profile.local));
  function updateRole(role: SpecialistRole, value: string) {
    save.reset(); setHostedApproved(false);
    setPending((p) => ({ ...p, revision: p?.revision ?? data.revision,
      role_defaults: { ...p?.role_defaults, [role]: value || null } }));
  }
  function updateGlobal(value: string) {
    save.reset(); setHostedApproved(false);
    setPending((p) => ({ ...p, revision: p?.revision ?? data.revision, global_profile_id: value || null }));
  }
  function updateStep(step: string, value: string) {
    save.reset(); setHostedApproved(false);
    setPending((p) => ({ ...p, revision: p?.revision ?? data.revision, overrides: { ...p?.overrides, [step]: value || null } }));
  }
  function discard() { setPending(null); setHostedApproved(false); save.reset(); }
  const currentMissing = choice && !data.profiles.some((p) => p.id === choice);
  return <section aria-labelledby={id + "-title"} className="max-w-3xl space-y-7">
    <header className="flex flex-wrap items-center justify-between gap-3"><h2 id={id + "-title"} className="text-heading font-semibold">Models &amp; providers</h2>
      <Button type="button" variant="outline" disabled={query.isFetching || save.isPending} onClick={() => void query.refetch()}>{query.isFetching ? "Refreshing…" : "Refresh catalog"}</Button></header>
    {query.isError && <p role="alert" className={caption}>Could not refresh the catalog. Showing the last available settings.</p>}
    <section aria-label="Provider connections" className="space-y-2">
      <h3 className={heading}>Providers</h3>
      <ul className="grid gap-2 sm:grid-cols-3">{data.providers.map((p) => {
        const models = data.profiles.filter((m) => m.provider === p.id && !m.current_only);
        const count = models.filter((m) => m.available).length;
        const down = models.length > 0 && models.every((m) => m.status === "unreachable");
        return <li key={p.id} className="min-w-0 rounded-xl border border-border bg-surface-container-low p-3">
          <div className="font-semibold">{p.label || providerNames[p.id]}</div>
          <p className={caption}>{p.configured && (p.local ? "Local · " : "Hosted · ")}{!p.configured ? "Not configured" : down ? "Endpoint unreachable" : count ? `${count} available model${count === 1 ? "" : "s"}` : "No available models"}</p></li>;
      })}</ul>
      <details className="text-caption"><summary className="w-fit cursor-pointer rounded py-1 font-semibold focus-visible:outline-secondary">Configure providers on the backend</summary>
        <p className="mt-2">In the backend bundle’s private <code>operator.env</code>, configure the provider and permitted models. For a source checkout, use the private settings file selected by <code>LUCID_ENV_FILE</code>. Restart the backend services, then refresh the catalog.</p>
        <ul className="mt-2 list-disc space-y-1 pl-4">
          <li>Ollama uses <code>LLM_OLLAMA_BASE_URL</code> and <code>LLM_OLLAMA_MODEL</code>.</li>
          <li>OpenRouter uses <code>LLM_OPENROUTER_API_KEY</code> and <code>LLM_OPENROUTER_MODEL</code>.</li>
          <li>Direct OpenAI uses <code>LLM_OPENAI_API_KEY</code> and <code>LLM_OPENAI_MODEL</code>.</li>
        </ul>
      </details>
    </section>
    <fieldset disabled={save.isPending} className="space-y-5">
      <div className="rounded-xl border border-border p-4">
        <label htmlFor={id + "-global"} className={heading}>Global model</label>
        <select id={id + "-global"} value={choice ?? ""} onChange={(e) => updateGlobal(e.target.value)} className={control}>
          <option value="">Backend default{data.global_operator_profile_id ? " · " + display(data.profiles, data.global_operator_profile_id) : ""}</option>
          {currentMissing && <option value={choice} disabled>Saved model unavailable</option>}
          <ModelOptions profiles={data.profiles} current={choice} />
        </select>
        <p className={"mt-2 " + caption}>Chat, scheduled jobs and other general steps can follow this model. Decision and extraction steps have separate defaults. Restricted financial sources require local processing.</p>
      </div>
      {(data.roles ?? []).map((role) => {
        const selected = roleChoice(role);
        const profiles = data.profiles.filter((p) => role.eligible_profile_ids.includes(p.id)
          || (role.id === "decision" && p.role === "decision" && !p.local) || p.id === selected);
        return <div key={role.id} className="rounded-xl border border-border p-4">
          <label htmlFor={id + role.id} className={heading}>{role.label} model</label>
          <p className={caption}>{role.id === "decision"
            ? "Classifies records and makes bounded decisions. Automatic classification uses a local model."
            : "Extracts structured fields from records. Extraction uses a local model."}</p>
          <select id={id + role.id} className={control} value={selected ?? ""} onChange={(e) => updateRole(role.id, e.target.value)}>
            <option value="">Backend default · {display(data.profiles, role.operator_profile_id)}</option>
            {selected && !profiles.some((p) => p.id === selected) && <option value={selected} disabled>Previous selection unavailable</option>}
            <ModelOptions profiles={profiles.map((p) => !role.eligible_profile_ids.includes(p.id)
              ? { ...p, available:false, status: p.status === "available" ? "manual_consent_required" : p.status } : p)}
              current={selected} role={role.id} />
          </select>
        </div>;
      })}
      <details className="rounded-xl border border-border p-4">
        <summary className={"cursor-pointer rounded focus-visible:outline-secondary " + heading}>Advanced step overrides</summary>
        <h3 className={"mt-3 " + heading}>Model by step</h3>
        <ul className="mt-2 divide-y divide-border border-y border-border">{data.steps.map((step,index) => {
          const override = pending?.overrides && step.id in pending.overrides ? pending.overrides[step.id] : step.profile_id;
          const role = data.roles?.find((entry) => entry.id === step.role);
          const inactive = !!step.inactive_override && override === step.profile_id;
          const options = data.profiles.filter((p) => step.eligible_profile_ids.includes(p.id) && (!step.local_only || p.local));
          const resolved = effectiveStep(step,override);
          const selected = data.profiles.find((p) => p.id === resolved);
          const expanded = editing === step.id;
          return <li key={step.id} className="space-y-2 py-3">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="min-w-0"><h4 className="break-words text-body-dense font-semibold">{step.label}</h4>
                <p className={"break-words " + caption}>{override && !inactive ? "Override" : role ? role.label + " default" : choice && resolved === choice ? "Global" : "Backend default"} · {display(data.profiles,resolved)}{selected && !selected.available && " · Unavailable"}</p>
                {inactive && <p className={caption}>Previous override · {display(data.profiles,override)}. Choose the role default to clear it.</p>}
                {step.local_only && <p className={caption}>Requires a local model.</p>}
              </div>
              <Button type="button" size="sm" variant="outline" aria-expanded={expanded} aria-controls={id + "-step-" + index}
                aria-label={(expanded ? "Close " : "Change ") + step.label} onClick={() => setEditing(expanded ? null : step.id)}>{expanded ? "Close" : "Change"}</Button>
            </div>
            {expanded && <div id={id + "-step-" + index}><label className="text-caption font-semibold">{step.label} model
              <select className={control} value={override ?? ""} onChange={(e) => updateStep(step.id,e.target.value)}>
                <option value="">{role ? "Follow " + role.label.toLowerCase() + " default" : step.native ? "Use specialized local default" : "Follow global default"}</option>
                {override && !options.some((p) => p.id === override) && <option value={override} disabled>Previous selection · {display(data.profiles, override)}</option>}
                <ModelOptions profiles={options} current={override} role={step.role ?? "general"} />
              </select></label>
              {!options.some((p) => p.available) && <p className={caption}>No eligible override is available. Check the provider configuration.</p>}
            </div>}
          </li>;
        })}</ul>
      </details>
      <div className={dirty ? "sticky bottom-0 z-10 space-y-2 border-t border-border bg-surface py-3" : "space-y-2"}>
      {needsHosted && <label className="flex items-start gap-2 text-caption"><input type="checkbox" className="mt-1" checked={hostedApproved} onChange={(e) => setHostedApproved(e.target.checked)} />Allow these hosted choices to receive eligible prompts and source excerpts.</label>}
      {(save.isError || stale) && <div role="alert" className="space-y-2 text-caption text-status-failed">
        <p>{stale ? "Model settings changed elsewhere. Reload the saved settings to continue." : save.error?.message}</p>
        {stale && <Button type="button" variant="outline" onClick={() => { discard(); void query.refetch(); }}>Reload saved settings</Button>}
      </div>}
      <div className="flex flex-wrap items-center gap-2"><Button type="button" disabled={!dirty || stale || (needsHosted && !hostedApproved)} onClick={() => { if (changes && dirty && !stale) save.mutate(changes); }}>
        {save.isPending ? "Saving…" : "Save changes"}</Button>
        {dirty && <Button type="button" variant="ghost" onClick={discard}>Discard changes</Button>}
        {save.isSuccess && !dirty && <span role="status" className={caption}>Model settings saved.</span>}
      </div></div>
    </fieldset>
  </section>;
}

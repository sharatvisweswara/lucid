import { Link } from "@tanstack/react-router";
import { ModelOptions } from "@/components/settings/models/ModelOptions";
import { profileName, type ModelSettings } from "@/data/modelSettings";

export function ChatModelPicker({ settings, choice, onChange, loading, failed, refresh }: {
  settings?: ModelSettings; choice: string; onChange: (id: string) => void; loading: boolean; failed: boolean; refresh: () => void;
}) {
  const step = settings?.steps.find((s) => s.id === "chat");
  const options = settings?.profiles.filter((p) => step?.eligible_profile_ids.includes(p.id) && ((p.role ?? "general") === "general" || p.id === step.effective_profile_id || p.id === choice)) ?? [];
  const fallback = options.find((p) => p.id === step?.effective_profile_id);
  const chosen = choice ? options.find((p) => p.id === choice) : fallback;
  if (failed) return <p role="alert" className="text-caption text-status-failed">Could not load Chat models. <button type="button" onClick={refresh} className="underline">Try again</button></p>;
  return <div className="space-y-1 text-caption">
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
      <label className="flex min-w-0 max-w-full flex-wrap items-center gap-2 font-semibold">Chat model
        <select className="min-h-9 max-w-full rounded-lg border border-border bg-surface px-2 text-on-surface focus-visible:outline-secondary" value={choice} disabled={loading} onChange={(e) => onChange(e.target.value)}>
          <option value="">{loading ? "Loading models…" : "Use Chat default" + (fallback ? " · " + profileName(fallback) : " · Unavailable")}</option>
          {choice && !options.some((p) => p.id === choice) && <option value={choice} disabled>Saved choice unavailable</option>}
          <ModelOptions profiles={options} current={choice || step?.effective_profile_id} />
        </select>
      </label>
      <Link to="/settings" search={{tab:"models"}} className="text-secondary underline">Model settings</Link>
    </div>
    {!loading && !chosen?.available && <p role="status">Choose an available Chat model or update the provider in Settings.</p>}
    {chosen && !chosen.local && <p className="text-muted-foreground">Messages and eligible source excerpts in this conversation go to the hosted provider. Restricted financial sources require a local model.</p>}
  </div>;
}

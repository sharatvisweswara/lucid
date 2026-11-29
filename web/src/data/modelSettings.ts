export type ModelProviderId = "ollama" | "openrouter" | "openai";
export type SpecialistRole = "decision" | "extraction";
export type ModelRole = "general" | SpecialistRole | "legacy";
export interface ModelRoleDefault {
  id: SpecialistRole;
  label: string;
  profile_id: string | null;
  operator_profile_id: string | null;
  eligible_profile_ids: string[];
}
export interface ModelProfile {
  id: string;
  label: string;
  model: string;
  provider: ModelProviderId;
  local: boolean;
  available: boolean;
  status: string;
  version: string;
  role?: ModelRole;
  tier?: "small" | "medium" | "large" | null;
  current_only?: boolean;
}
export interface ModelStep {
  role?: Exclude<ModelRole,"legacy">;
  inactive_override?: boolean;
  id: string;
  label: string;
  profile_id: string | null;
  effective_profile_id: string | null;
  operator_profile_id?: string | null;
  local_only: boolean;
  native: boolean;
  eligible_profile_ids: string[];
}
export interface ModelSettings {
  revision: number;
  profiles: ModelProfile[];
  providers: { id: ModelProviderId; label: string; configured: boolean; local: boolean }[];
  global_profile_id: string | null;
  global_overridden: boolean;
  global_operator_profile_id?: string | null;
  steps: ModelStep[];
  roles?: ModelRoleDefault[];
}
export interface ModelSettingsUpdate {
  revision: number;
  global_profile_id?: string | null;
  overrides?: Record<string, string | null>;
  role_defaults?: Partial<Record<SpecialistRole,string|null>>;
}
type Request = <T>(path: string, init?: RequestInit) => Promise<T>;
export function createModelSettingsApi(request: Request) {
  return {
    read: () => request<ModelSettings>("/model-settings"),
    save: (update: ModelSettingsUpdate) => request<ModelSettings>("/model-settings", {
      method: "PATCH", body: JSON.stringify(update),
    }),
  };
}
export type ModelSettingsApi = ReturnType<typeof createModelSettingsApi>;
export const providerNames: Record<ModelProviderId,string> = { ollama: "Ollama", openrouter: "OpenRouter", openai: "OpenAI" };
export function profileName(profile: Pick<ModelProfile, "provider"|"model"|"local"|"tier">) {
  const tier = profile.tier ? profile.tier[0].toUpperCase() + profile.tier.slice(1) + " · " : "";
  return `${providerNames[profile.provider]} · ${tier}${profile.model} · ${profile.local ? "Local" : "Hosted"}`;
}
export function profileStatus(status: string) {
  if (status === "manual_consent_required") return "Unavailable for automatic classification";
  if (status === "restricted") return "Excluded by operator";
  if (status === "unconfigured") return "Provider unconfigured";
  if (status === "incompatible") return "Local tools unavailable";
  return status === "missing" ? "Model missing" : status === "unreachable" ? "Endpoint unreachable" : "Unavailable";
}

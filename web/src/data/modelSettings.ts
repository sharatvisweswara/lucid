export type ModelProviderId = "ollama" | "openrouter" | "openai";
export interface ModelProfile {
  id: string;
  label: string;
  model: string;
  provider: ModelProviderId;
  local: boolean;
  available: boolean;
  status: string;
  version: string;
}
export interface ModelStep {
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
}
export interface ModelSettingsUpdate {
  revision: number;
  global_profile_id?: string | null;
  overrides?: Record<string, string | null>;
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
export function profileName(profile: Pick<ModelProfile, "provider"|"model"|"local">) {
  return `${providerNames[profile.provider]} · ${profile.model} · ${profile.local ? "Local" : "Hosted"}`;
}
export function profileStatus(status: string) {
  return status === "missing" ? "Model missing" : status === "unreachable" ? "Endpoint unreachable" : "Unavailable";
}

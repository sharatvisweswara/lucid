import { profileName, providerNames, profileStatus, type ModelProfile, type ModelProviderId } from "@/data/modelSettings";

export function ModelOptions({ profiles, current, role = "general" }: {
  profiles: ModelProfile[]; current?: string | null; role?: "general" | "decision" | "extraction";
}) {
  return <>{(Object.keys(providerNames) as ModelProviderId[]).map((id) => {
    const group = profiles.filter((profile) => profile.provider === id && (profile.id === current || (!profile.current_only && (profile.role ?? "general") === role)));
    return group.length > 0 && <optgroup key={id} label={providerNames[id]}>
      {group.map((profile) => <option key={profile.id} value={profile.id} disabled={!profile.available || !!profile.current_only || (profile.role ?? "general") !== role}>
        {(profile.current_only || (profile.role ?? "general") !== role) && "Previous selection · "}{profileName(profile)}{!profile.available && " · " + profileStatus(profile.status)}
      </option>)}
    </optgroup>;
  })}</>;
}

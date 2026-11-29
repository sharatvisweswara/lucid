import { providerNames, profileStatus, type ModelProfile, type ModelProviderId } from "@/data/modelSettings";

export function ModelOptions({ profiles }: { profiles: ModelProfile[] }) {
  return <>{(Object.keys(providerNames) as ModelProviderId[]).map((id) => {
    const group = profiles.filter((profile) => profile.provider === id);
    return group.length > 0 && <optgroup key={id} label={providerNames[id]}>
      {group.map((profile) => <option key={profile.id} value={profile.id} disabled={!profile.available}>
        {providerNames[id]} · {profile.model} · {profile.local ? "Local" : "Hosted"}{!profile.available && " · " + profileStatus(profile.status)}
      </option>)}
    </optgroup>;
  })}</>;
}

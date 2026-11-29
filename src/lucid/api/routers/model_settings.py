"""Public provider availability and operator model selections. Credentials stay on the server."""

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from lucid import model_routing as routing
from lucid.api.errors import APIError
from lucid.db import async_session
from lucid.schedules.profiles import list_profiles

router = APIRouter(prefix="/model-settings", tags=["models"])


class Update(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=0)
    global_profile_id: str | None = Field(default=None, max_length=200)
    role_defaults: dict[str, str | None] = Field(default_factory=dict, max_length=2)
    overrides: dict[str, str | None] = Field(default_factory=dict, max_length=len(routing.STEPS))


async def result(profiles):
    async with async_session() as s:
        row = await routing.preferences(s)
        configured = list(routing.endpoints().values())
        providers = [
            {
                "id": name,
                "label": label,
                "configured": any(c.name == name for c in configured),
                "local": any(c.name == name and routing.local(c) for c in configured),
            }
            for name, label in routing.PROVIDERS.items()
        ]
        steps = []
        for key, label in routing.STEPS.items():
            operator = routing.pinned(routing.operator_default(key, row))["id"]
            override = (row.overrides or {}).get(key) if row else None
            try:
                effective = routing.pinned(routing.selected(key, row))["id"]
            except ValueError:
                effective = (
                    override
                    or (row.global_profile_id if row and key != routing.CLASSIFIER else None)
                    or operator
                )
            role = routing.step_role(key)
            eligible = [
                p["id"]
                for p in profiles
                if (p.get("role", "general") == role and (role != "decision" or p["local"]))
                or p["id"] in {override, effective, operator}
            ]
            steps.append(
                {
                    "id": key,
                    "label": label,
                    "role": role,
                    "profile_id": override,
                    "effective_profile_id": effective,
                    "operator_profile_id": operator,
                    "inactive_override": bool(
                        override and effective != override and role == "extraction"
                    ),
                    "local_only": role != "general",
                    "native": key == routing.CLASSIFIER,
                    "eligible_profile_ids": eligible,
                }
            )
        operator = routing.pinned(routing.settings.llm_provider_config)["id"]
        return {
            "revision": row.revision if row else 0,
            "profiles": profiles,
            "roles": [
                {
                    "id": role,
                    "label": role.title(),
                    "profile_id": (row.role_defaults or {}).get(role) if row else None,
                    "operator_profile_id": routing.pinned(routing.native(keys[0]))["id"],
                    "eligible_profile_ids": [
                        p["id"]
                        for p in profiles
                        if p.get("role") == role and (role != "decision" or p["local"])
                    ],
                }
                for role, keys in routing.ROLE_STEPS.items()
            ],
            "providers": providers,
            "steps": steps,
            "global_operator_profile_id": operator,
            "global_overridden": bool(row and row.global_profile_id),
            "global_profile_id": (row.global_profile_id if row else None) or operator,
        }


@router.get("")
async def get_settings():
    return await result(await list_profiles())


@router.patch("")
async def update_settings(body: Update):
    if set(body.overrides) - routing.STEPS.keys():
        raise APIError("invalid_model_step", "Unknown model step.", 422)
    # Catalog access is outside the transaction. Every accepted selection is an
    # exact advertised/configured model ID; editing other settings can clear a stale route.
    profiles = await list_profiles()
    if set(body.role_defaults) - routing.ROLE_STEPS.keys():
        raise APIError("invalid_model_role", "Unknown model role.", 422)
    available = {
        p["id"]: p["role"]
        for p in profiles
        if p["available"] and not p["current_only"] and (p["role"] != "decision" or p["local"])
    }
    choices = [("general", body.global_profile_id), *body.role_defaults.items()]
    choices.extend((routing.step_role(step), profile) for step, profile in body.overrides.items())
    if any(profile is not None and available.get(profile) != role for role, profile in choices):
        raise APIError(
            "model_incompatible", "Choose an available model approved for this role.", 422
        )
    async with async_session() as s, s.begin():
        row = await routing.preferences(s, lock=True)
        if row.revision != body.revision:
            raise APIError("stale_revision", "Model settings changed. Reload before editing.", 409)
        if "global_profile_id" in body.model_fields_set:
            row.global_profile_id = body.global_profile_id
        overrides = dict(row.overrides or {})
        for step, profile in body.overrides.items():
            if profile is None:
                overrides.pop(step, None)
            else:
                overrides[step] = profile
        role_defaults = dict(row.role_defaults or {})
        for role, profile in body.role_defaults.items():
            if profile is None:
                role_defaults.pop(role, None)
            else:
                role_defaults[role] = profile
        row.role_defaults = role_defaults
        row.overrides = overrides
        row.revision += 1
    return await result(profiles)

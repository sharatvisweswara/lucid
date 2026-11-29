"""Resolve each inference to one credential-bound backend endpoint and model."""

import hashlib
import json
import re
from dataclasses import replace

from sqlalchemy.dialects.postgresql import insert

from lucid.config import settings
from lucid.db import async_session
from lucid.ingest.policy import is_local_provider
from lucid.models.knowledge import ModelRoutingSettings

PROVIDERS = {"ollama": "Ollama", "openrouter": "OpenRouter", "openai": "OpenAI"}
STEPS = {
    "chat": "Chat",
    "schedules": "Scheduled jobs",
    "document_summary": "Document summaries",
    "document_title": "Document titles",
    "entity_extraction": "Entity and relationship extraction",
    "email_triage": "Email triage",
    "email_cleanup": "Email content cleanup",
    "slack_summary": "Slack thread summaries",
    "ask": "Ask",
    "understanding_classification": "Understanding classification",
    "understanding_extraction": "Understanding object extraction",
    "understanding_entities": "Understanding entity extraction and verification",
}
CLASSIFIER = "understanding_classification"
NATIVE = {CLASSIFIER, "understanding_extraction", "understanding_entities"}
ROLE_STEPS = {
    "decision": (CLASSIFIER,),
    "extraction": ("understanding_extraction", "understanding_entities"),
}


def step_role(step):
    return next((role for role, steps in ROLE_STEPS.items() if step in steps), "general")


HOSTED_DECISIONS = {"openai": "gpt-6-luna", "openrouter": "openai/gpt-6-luna-decisions"}


def specialist_routes(role):
    step = ROLE_STEPS[role][0]
    base = native(step)
    names = (
        (base.model, "lucid-d3-8k", "lucid-tev-8k")
        if role == "decision"
        else (base.model, "numind/nuextract3:Q4_K_M")
    )
    routes = [replace(base, model=name) for name in dict.fromkeys(names)]
    if role == "decision":
        routes += [
            replace(settings.provider_config(provider), model=model)
            for provider, model in HOSTED_DECISIONS.items()
        ]
    return routes


def specialist_match(cfg, role):
    return (
        local(cfg) or (role == "decision" and HOSTED_DECISIONS.get(cfg.name) == cfg.model)
    ) and any(version(cfg) == version(candidate) for candidate in specialist_routes(role))


MODEL_ID = re.compile(r"[a-zA-Z0-9._~:/@+\-]{1,160}")


def version(cfg):
    return hashlib.sha256(
        json.dumps([cfg.name, cfg.base_url.rstrip("/"), cfg.model]).encode()
    ).hexdigest()


def route_key(cfg):
    return hashlib.sha256(json.dumps([cfg.name, cfg.base_url.rstrip("/")]).encode()).hexdigest()[
        :16
    ]


def native(step):
    base = settings.understanding_base_url.rstrip("/").removesuffix("/v1") + "/v1"
    cfg = settings.provider_config("ollama")
    # Native Ollama historically used a local, unauthenticated endpoint.
    return replace(
        cfg,
        base_url=base,
        model=settings.understanding_classifier_model
        if step == CLASSIFIER
        else settings.understanding_extractor_model,
        api_key=cfg.api_key if cfg.base_url == base else "ollama",
    )


def operator_default(step, row=None):
    if step in NATIVE:
        return native(step)
    if step in {"chat", "schedules"}:
        return settings.chat_llm_provider_config
    return settings.llm_provider_config


def usable(cfg):
    return bool(cfg.api_key.strip() and MODEL_ID.fullmatch(cfg.model))


def public(cfg, profile_id=None):
    return {
        "id": profile_id or "model-" + version(cfg)[:24],
        "label": f"{PROVIDERS[cfg.name]} · {cfg.model}",
        "model": cfg.model,
        "provider": cfg.name,
        "local": is_local_provider(cfg),
        "version": version(cfg),
    }


def configured():
    chat = settings.chat_llm_provider_config
    values = [chat, settings.llm_provider_config]
    values += [replace(chat, model=m) for m in settings.scheduled_ai_models]
    for name in PROVIDERS:
        cfg = settings.provider_config(name)
        values += [
            cfg,
            *(replace(cfg, model=m) for m in getattr(settings, "llm_" + name + "_models")),
        ]
    values += [cfg for role in ROLE_STEPS for cfg in specialist_routes(role)]
    seen = set()
    for cfg in values:
        if usable(cfg) and version(cfg) not in seen:
            seen.add(version(cfg))
            yield public(cfg), cfg


def endpoints():
    # A hosted provider can be configured with just its key and discover its catalog.
    values = [
        settings.chat_llm_provider_config,
        *(settings.provider_config(n) for n in PROVIDERS),
        native(CLASSIFIER),
    ]
    return {route_key(cfg): cfg for cfg in reversed(values) if cfg.api_key.strip()}


def permitted(cfg, model):
    if not MODEL_ID.fullmatch(model):
        return False
    allowed = getattr(settings, "llm_" + cfg.name + "_models")
    return (
        not allowed
        or model in allowed
        or any(c.model == model and route_key(c) == route_key(cfg) for _, c in configured())
    )


def resolve_id(profile_id):
    for view, cfg in configured():
        if view["id"] == profile_id:
            return cfg
    parts = profile_id.split(":", 2)
    if len(parts) == 3 and parts[0] == "route":
        cfg = endpoints().get(parts[1])
        if cfg and permitted(cfg, parts[2]):
            return replace(cfg, model=parts[2])
    raise ValueError("The selected model is no longer configured")


def snap(profile_id):
    return public(resolve_id(profile_id), profile_id)


async def new_general_profile(profile_id):
    from lucid.schedules.profiles import CURATED, _present, advertised_models, verified_local_role

    cfg = resolve_id(profile_id)
    allowed = getattr(settings, "llm_" + cfg.name + "_models")
    if cfg.model not in CURATED[cfg.name] or (allowed and cfg.model not in allowed):
        raise ValueError("Choose an available general-purpose tier")
    if not _present(cfg.model, await advertised_models(cfg)) or (
        cfg.name == "ollama" and not await verified_local_role(cfg, "general")
    ):
        raise ValueError("The selected tier is unavailable")
    return public(cfg, profile_id)


def resolve_snapshot(snapshot):
    try:
        cfg = resolve_id(snapshot["id"])
    except ValueError:
        # Historical schedules used opaque hashes of the provider, URL and model.
        # A new operator default may remove that model from the initial choices.
        for endpoint in endpoints().values():
            model = snapshot.get("model", "")
            if not permitted(endpoint, model):
                continue
            candidate = replace(endpoint, model=model)
            digest = version(candidate)
            if snapshot["version"] == digest and snapshot["id"] == "model-" + digest[:24]:
                return candidate
        raise
    if version(cfg) != snapshot["version"]:
        raise ValueError("The saved model configuration has changed")
    return cfg


def pinned(cfg):
    for view, registered in configured():
        if version(registered) == version(cfg):
            return view
    return public(cfg, f"route:{route_key(cfg)}:{cfg.model}")


def local(cfg):
    return is_local_provider(cfg)


def capable(step, cfg):
    return step not in NATIVE or (local(cfg) and specialist_match(cfg, step_role(step)))


async def preferences(session, *, lock=False):
    if lock:
        await session.execute(
            insert(ModelRoutingSettings)
            .values(id=1, revision=0, overrides={})
            .on_conflict_do_nothing()
        )
    return await session.get(ModelRoutingSettings, 1, with_for_update=lock)


def selected(step, row, *, local_only=False):
    if step not in STEPS:
        raise ValueError("Unknown inference step")
    override = (row.overrides or {}).get(step) if row else None
    general = row.global_profile_id if row else None
    cfg = None
    if override:
        try:
            cfg = resolve_id(override)
        except ValueError:
            if step_role(step) != "extraction":
                raise
        # Before specialist roles, a regular text model could be saved here.
        # Keep the setting visible while executing only a compatible extractor.
        if step_role(step) == "extraction" and cfg and not specialist_match(cfg, "extraction"):
            cfg = None
    if cfg is None and step in NATIVE:
        role = step_role(step)
        role_defaults = getattr(row, "role_defaults", None) or {}
        ident = role_defaults.get(role)
        cfg = resolve_id(ident) if ident else native(step)
        if not specialist_match(cfg, role):
            raise ValueError("This role requires a compatible specialist model")
    if cfg is None:
        cfg = resolve_id(general) if general else operator_default(step, row)
    if local_only and not local(cfg):
        cfg = native(step) if step in NATIVE else settings.provider_config("ollama")
    if not usable(cfg) or not capable(step, cfg) or (local_only and not local(cfg)):
        raise ValueError("This operation requires a configured compatible local model")
    return cfg


async def resolve_step(step_id, *, local_only=False, session=None):
    if session is None:
        async with async_session() as db:
            return await resolve_step(step_id, local_only=local_only, session=db)
    return selected(step_id, await preferences(session), local_only=local_only)

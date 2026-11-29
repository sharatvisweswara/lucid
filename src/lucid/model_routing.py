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
    legacy_native = {"understanding_extractor_model", "understanding_base_url"}
    if step == CLASSIFIER or (
        step in NATIVE
        and (
            legacy_native.intersection(settings.model_fields_set)
            or (row and row.preserve_native_defaults)
        )
    ):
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
    values += [native(CLASSIFIER), native("understanding_extraction")]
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
    if step == CLASSIFIER:
        return local(cfg) and version(cfg) == version(native(step))
    return True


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
    if override:
        cfg = resolve_id(override)
    elif general and step != CLASSIFIER:
        cfg = resolve_id(general)
    else:
        cfg = operator_default(step, row)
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

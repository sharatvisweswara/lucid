"""Server-owned model choices for unattended inference. Secrets never enter run snapshots."""

import asyncio
import json
from dataclasses import replace

import httpx

from lucid.health import MAX_MODEL_BYTES, PROBE_SECONDS

TIERS = ("small", "medium", "large")
CURATED = {
    "ollama": ("LiquidAI/lfm2.5-350m:q4_0", "llama3.2:3b", "qwen3.5:4b"),
    "openrouter": (
        "anthropic/claude-haiku-5.5",
        "anthropic/claude-sonnet-5.5",
        "anthropic/claude-opus-5.5",
    ),
    "openai": ("gpt-5.6-luna", "gpt-5.6-terra", "gpt-5.6-sol"),
}


class ScheduleExecutionError(ValueError):
    """Finite, payload-free failure code suitable for run history."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _choices():
    """Registered legacy identities used when opening or replaying an existing schedule."""
    from lucid.model_routing import configured

    return configured()


def snapshot_profile(profile_id: str) -> dict:
    from lucid.model_routing import snap

    try:
        return snap(profile_id)
    except ValueError:
        raise ScheduleExecutionError("model_configuration_changed") from None


def resolve_profile(snapshot: dict, *, local_only: bool):
    from lucid.model_routing import local, resolve_snapshot

    try:
        cfg = resolve_snapshot(snapshot)
    except ValueError:
        raise ScheduleExecutionError("model_configuration_changed") from None
    if local_only and not local(cfg):
        raise ScheduleExecutionError("local_model_required")
    return cfg


def text_model(item, provider):
    # Some catalogs advertise several APIs in the same list. OpenRouter
    # declares output modalities, while direct OpenAI model IDs identify
    # the dedicated embedding, audio, image and realtime endpoint families.
    ident = item["id"]
    if not isinstance(ident, str):
        raise ValueError("Invalid advertised model")
    if provider == "openrouter":
        modes = (item.get("architecture") or {}).get("output_modalities")
        if ident in CURATED["openrouter"] and "tools" not in (
            item.get("supported_parameters") or []
        ):
            return False
        return not modes or "text" in modes
    if provider == "openai":
        return not (
            ident.startswith(
                (
                    "text-embedding-",
                    "tts-",
                    "whisper-",
                    "dall-e-",
                    "gpt-image-",
                    "omni-moderation-",
                    "text-moderation-",
                    "sora-",
                    "gpt-realtime",
                    "babbage-",
                    "davinci-",
                    "gpt-audio",
                )
            )
            or any(part in ident for part in ("-realtime-", "-transcribe", "-tts"))
        )
    return True


async def advertised_models(cfg, *, decisions=False):
    """Read only a trusted configured endpoint and suppress sensitive diagnostics."""
    async with httpx.AsyncClient(
        timeout=PROBE_SECONDS, trust_env=False, follow_redirects=False
    ) as client:
        try:
            async with (
                asyncio.timeout(PROBE_SECONDS),
                client.stream(
                    "GET",
                    cfg.base_url.rstrip("/") + "/models",
                    params={"output_modalities": "decisions"} if decisions else None,
                    headers={"Authorization": "Bearer " + cfg.api_key},
                ) as response,
            ):
                response.raise_for_status()
                raw = bytearray()
                async for part in response.aiter_bytes():
                    raw.extend(part)
                    if len(raw) > MAX_MODEL_BYTES:
                        raise ValueError
                return {
                    item["id"]
                    for item in json.loads(raw)["data"]
                    if (
                        "decisions"
                        in ((item.get("architecture") or {}).get("output_modalities") or [])
                        if decisions
                        else text_model(item, cfg.name)
                    )
                }
        except (httpx.HTTPError, TimeoutError, ValueError, KeyError, TypeError):
            raise ScheduleExecutionError("model_endpoint_unavailable") from None


def _present(model, ids):
    return model in ids or model + ":latest" in ids


async def require_available(cfg):
    from lucid.ingest.policy import ProcessingPolicyError, attest_local_model, is_local_provider

    if is_local_provider(cfg):
        try:
            await attest_local_model(cfg)
        except ProcessingPolicyError:
            raise ScheduleExecutionError("local_model_required") from None
    if not _present(cfg.model, await advertised_models(cfg)):
        raise ScheduleExecutionError("model_missing")


async def verified_local_role(cfg, role):
    from lucid.ingest.policy import (
        ProcessingPolicyError,
        _ollama_show,
        is_local_provider,
        verify_ollama_weights,
    )

    if not is_local_provider(cfg):
        return False
    try:
        data = await _ollama_show(cfg)
        verify_ollama_weights(data)
        from lucid.ingest.policy import verify_model_role

        verify_model_role(data, role)
        return True
    except (ProcessingPolicyError, httpx.HTTPError, ValueError, TypeError, TimeoutError):
        return False


async def saved_profiles():
    """Only expose extra model identities that the operator or an active schedule actually uses."""
    from sqlalchemy import select

    from lucid import model_routing as r
    from lucid.db import async_session
    from lucid.models.knowledge import AISchedule

    async with async_session() as s:
        row = await r.preferences(s)
        saved = [r.pinned(r.settings.llm_provider_config)]
        saved.extend(r.pinned(r.operator_default(step, row)) for step in r.STEPS)
        for ident in (
            [
                row.global_profile_id,
                *((row.overrides or {}).get(step) for step in r.STEPS),
                *(row.role_defaults or {}).values(),
            ]
            if row
            else []
        ):
            if ident:
                try:
                    saved.append(r.public(r.resolve_id(ident), ident))
                except ValueError:
                    # Discovered profile IDs include the original model slug even if credentials
                    # were removed. Never guess a provider or substitute an available model.
                    parts = ident.split(":", 2)
                    if len(parts) == 3 and parts[0] == "route" and r.MODEL_ID.fullmatch(parts[2]):
                        for provider in r.PROVIDERS:
                            endpoint = r.settings.provider_config(provider)
                            if r.route_key(endpoint) == parts[1]:
                                saved.append(r.public(replace(endpoint, model=parts[2]), ident))
                                break
        saved.extend(
            v
            for v in await s.scalars(
                select(AISchedule.definition["profile"])
                .where(
                    ~AISchedule.archived, AISchedule.definition["profile_id"].astext != "default"
                )
                .distinct()
            )
            if isinstance(v, dict)
        )
    return {p["id"]: p for p in saved if p.get("id")}


async def list_profiles() -> list[dict]:
    from lucid import model_routing as r

    saved = await saved_profiles()
    all_endpoints = r.endpoints()
    results = dict(
        zip(
            all_endpoints,
            await asyncio.gather(
                *(advertised_models(cfg) for cfg in all_endpoints.values()), return_exceptions=True
            ),
            strict=True,
        )
    )

    router = r.settings.provider_config("openrouter")
    router_decisions = set()
    if router.api_key.strip():
        try:
            router_decisions = await advertised_models(router, decisions=True)
        except ScheduleExecutionError as exc:
            router_decisions = exc

    def status(cfg, role=None):
        if not cfg.api_key.strip():
            return "unconfigured"
        result = (
            router_decisions
            if cfg.name == "openrouter" and role == "decision"
            else results.get(r.route_key(cfg))
        )
        if result is None or isinstance(result, BaseException):
            return "unreachable"
        return "available" if _present(cfg.model, result) else "missing"

    rows = []
    local_checks = []

    def add(cfg, role, tier=None):
        view = r.pinned(cfg)
        allowed = getattr(r.settings, "llm_" + cfg.name + "_models")
        state = "restricted" if allowed and cfg.model not in allowed else status(cfg, role)
        if role == "decision" and cfg.name != "ollama" and state == "available":
            state = "manual_consent_required"
        if cfg.name == "ollama" and state == "available":
            local_checks.append((len(rows), cfg, role))
        rows.append(
            {
                **view,
                "role": role,
                "tier": tier,
                "current_only": False,
                "status": state,
                "available": state == "available",
            }
        )

    for provider, models in CURATED.items():
        base = r.settings.provider_config(provider)
        for tier, model in zip(TIERS, models, strict=True):
            add(replace(base, model=model), "general", tier)
    for role in r.ROLE_STEPS:
        for cfg in r.specialist_routes(role):
            if not any(p["id"] == r.pinned(cfg)["id"] for p in rows):
                add(cfg, role)
    checked = await asyncio.gather(
        *(verified_local_role(cfg, role) for _, cfg, role in local_checks)
    )
    for (index, _, _), ok in zip(local_checks, checked, strict=True):
        if not ok:
            rows[index].update(status="incompatible", available=False)
    listed = {p["id"] for p in rows}
    for ident, snap in saved.items():
        if ident in listed or not isinstance(snap.get("model"), str):
            continue
        try:
            cfg = r.resolve_snapshot(snap)
            view = r.public(cfg, ident)
            state = status(cfg)
        except (KeyError, ValueError):
            # A schedule keeps its own immutable snapshot if an operator later removes its route.
            view = {
                key: snap.get(key)
                for key in ("id", "label", "model", "local", "version", "provider")
            }
            state = "missing"
        rows.append(
            {
                **view,
                "role": "legacy",
                "tier": None,
                "current_only": True,
                "status": state,
                "available": state == "available",
            }
        )
    return rows

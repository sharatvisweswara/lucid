"""Server-owned model choices for unattended inference. Secrets never enter run snapshots."""

import asyncio
import json
from dataclasses import replace

import httpx

from lucid.health import MAX_MODEL_BYTES, PROBE_SECONDS


class ScheduleExecutionError(ValueError):
    """Finite, payload-free failure code suitable for run history."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _choices():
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


async def advertised_models(cfg):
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
                    item["id"] for item in json.loads(raw)["data"] if text_model(item, cfg.name)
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


async def list_profiles() -> list[dict]:
    from lucid.model_routing import endpoints, permitted, public, route_key

    choices = list(_choices())
    registered = {(route_key(cfg), cfg.model) for _, cfg in choices}
    all_endpoints = endpoints()
    results = dict(
        zip(
            all_endpoints,
            await asyncio.gather(
                *(advertised_models(cfg) for cfg in all_endpoints.values()), return_exceptions=True
            ),
            strict=True,
        )
    )
    for key, cfg in all_endpoints.items():
        result = results[key]
        if isinstance(result, BaseException):
            continue
        for model in sorted(result):
            if (key, model) in registered or not permitted(cfg, model):
                continue
            item = replace(cfg, model=model)
            choices.append((public(item, f"route:{key}:{model}"), item))
    rows = []
    for view, cfg in choices:
        result = results.get(route_key(cfg))
        status = (
            "unreachable"
            if result is None or isinstance(result, BaseException)
            else "available"
            if _present(cfg.model, result)
            else "missing"
        )
        rows.append({**view, "available": status == "available", "status": status})
    return rows

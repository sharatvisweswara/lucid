"""Server-owned model choices for unattended inference. Secrets never enter run snapshots."""

import asyncio
import hashlib
import json
from dataclasses import replace

import httpx

from lucid.config import settings
from lucid.deployment import _valid_endpoint
from lucid.health import MAX_MODEL_BYTES, PROBE_SECONDS
from lucid.ingest.policy import _local_endpoint


class ScheduleExecutionError(ValueError):
    """Finite, payload-free failure code suitable for run history."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _choices():
    chat = settings.chat_llm_provider_config
    roles = [("Chat", chat), ("Generation", settings.llm_provider_config)]
    roles.extend(("Chat", replace(chat, model=m)) for m in settings.scheduled_ai_models)
    seen = set()
    for role, cfg in roles:
        base = cfg.base_url.rstrip("/")
        if not cfg.model.strip() or not cfg.api_key.strip() or not _valid_endpoint(base):
            continue
        identity = (base, cfg.model)
        if identity in seen:
            continue
        seen.add(identity)
        digest = hashlib.sha256(json.dumps([cfg.name, *identity]).encode()).hexdigest()
        yield (
            {
                "id": "model-" + digest[:24],
                "label": f"{role} · {cfg.model}",
                "model": cfg.model,
                "local": _local_endpoint(base),
                "version": digest,
            },
            cfg,
        )


def snapshot_profile(profile_id: str) -> dict:
    for public, _cfg in _choices():
        if public["id"] == profile_id:
            return public
    raise ScheduleExecutionError("model_configuration_changed")


def resolve_profile(snapshot: dict, *, local_only: bool):
    for public, cfg in _choices():
        if public["id"] == snapshot.get("id") and public["version"] == snapshot.get("version"):
            if local_only and not public["local"]:
                raise ScheduleExecutionError("local_model_required")
            return cfg
    raise ScheduleExecutionError("model_configuration_changed")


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
                ids = {item["id"] for item in json.loads(raw)["data"]}
                if not all(isinstance(i, str) for i in ids):
                    raise ValueError
                return ids
        except (httpx.HTTPError, TimeoutError, ValueError, KeyError, TypeError):
            raise ScheduleExecutionError("model_endpoint_unavailable") from None


def _present(model, ids):
    return model in ids or model + ":latest" in ids


async def require_available(cfg):
    if not _present(cfg.model, await advertised_models(cfg)):
        raise ScheduleExecutionError("model_missing")


async def list_profiles() -> list[dict]:
    choices = list(_choices())
    endpoints = {(cfg.base_url, cfg.api_key): cfg for _, cfg in choices}
    results = dict(
        zip(
            endpoints,
            await asyncio.gather(
                *(advertised_models(cfg) for cfg in endpoints.values()), return_exceptions=True
            ),
            strict=True,
        )
    )
    rows = []
    for public, cfg in choices:
        result = results[(cfg.base_url, cfg.api_key)]
        status = (
            "unreachable"
            if isinstance(result, BaseException)
            else "available"
            if _present(cfg.model, result)
            else "missing"
        )
        rows.append({**public, "available": status == "available", "status": status})
    return rows

"""Pin a resolved text-generation route for one logical pipeline operation."""

import json
from contextlib import AsyncExitStack, contextmanager
from contextvars import ContextVar
from functools import wraps

from lucid.config import LLMProviderConfig
from lucid.ingest.policy import ProcessingPolicyError, is_local_provider

_current: ContextVar[LLMProviderConfig | None] = ContextVar("pipeline_model", default=None)
_clients = ContextVar("pipeline_clients", default=None)
_restricted = ContextVar("pipeline_local_only", default=False)
_input = ContextVar("pipeline_original_input", default=None)
_pins = ContextVar("pipeline_model_pins", default=None)


def own_http_client(http_client):
    if stack := _clients.get():
        stack.push_async_callback(http_client.aclose)
    return http_client


def generation_parameters(cfg, temperature, max_tokens):
    if cfg.name != "openai":
        return {"temperature": temperature, "max_tokens": max_tokens}
    result = {"max_completion_tokens": max_tokens}
    if not cfg.model.lower().startswith(("o1", "o3", "o4", "gpt-5")):
        result["temperature"] = temperature
    return result


def current_provider():
    return _current.get()


def requires_local():
    return _restricted.get()


@contextmanager
def pipeline_scope(*, local_only=False, routes=None, new_source=False):
    source_token = _input.set(None) if new_source else None
    restriction = _restricted.set(local_only or _restricted.get())
    pinned = _pins.set({**(_pins.get() or {}), **(routes or {})})
    try:
        yield
    finally:
        if source_token is not None:
            _input.reset(source_token)
        _pins.reset(pinned)
        _restricted.reset(restriction)


def set_source_input(text):
    # All derivatives share the original's clearance, including shortened
    # summaries/titles that no longer contain the financial signal themselves.
    _input.set({"text": text, "cleared": None})


async def cleared_input(text):
    from lucid.ingest.policy import local_screen

    origin = _input.get()
    if origin is not None:
        if origin["cleared"] is None:
            origin["cleared"] = await local_screen(origin["text"])
        if not origin["cleared"]:
            return False
    return await local_screen(text)


async def selected(step):
    from lucid.model_routing import resolve_step

    cfg = (_pins.get() or {}).get(step)
    if cfg is None:
        cfg = await resolve_step(step, local_only=requires_local())
    if requires_local() and not is_local_provider(cfg):
        raise ProcessingPolicyError("This source requires a local model.")
    return cfg


def routed(step, *, evidence=None):
    def decorate(fn):
        @wraps(fn)
        async def run(*args, **kwargs):
            cfg = await selected(step)
            screened_local = False
            if not is_local_provider(cfg):
                from lucid.model_routing import resolve_step

                text = (
                    evidence(*args, **kwargs)
                    if evidence
                    else json.dumps([args, kwargs], ensure_ascii=False, default=str)
                )
                if not await cleared_input(text):
                    screened_local = True
                    cfg = await resolve_step(step, local_only=True)
                    if not is_local_provider(cfg):
                        raise ProcessingPolicyError("This input requires a local model.")
            if is_local_provider(cfg):
                from lucid.ingest.policy import attest_local_model

                await attest_local_model(cfg)
            token = _current.set(cfg)
            async with AsyncExitStack() as stack:
                stack.enter_context(pipeline_scope(local_only=screened_local))
                lifetime = _clients.set(stack)
                try:
                    return await fn(*args, **kwargs)
                finally:
                    _clients.reset(lifetime)
                    _current.reset(token)

        return run

    return decorate

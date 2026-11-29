"""Source-declared processing restrictions, shared by every input adapter."""

import ipaddress
import json
from urllib.parse import urlsplit

import httpx

from lucid.config import settings


class ProcessingPolicyError(ValueError):
    """A source's processing restriction needs a user-visible settings correction."""


def _local_endpoint(url):
    try:
        parsed = urlsplit(url)
        host = parsed.hostname or ""
        _ = parsed.port  # Validate malformed ports before accepting a local hostname.
    except ValueError:
        return False
    if (
        parsed.scheme not in {"http", "https"}
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        return False
    if host in {"localhost", "host.docker.internal", "host.containers.internal", "ollama"}:
        return True
    try:
        address = ipaddress.ip_address(host)
        return address.is_loopback or (address.is_private and not address.is_unspecified)
    except ValueError:
        return False


FINANCIAL_SOURCES = {"privacy", "plaid", "teller"}


def is_restricted(meta, source=None):
    meta = meta or {}
    return (
        meta.get("processing_policy") == "local_only"
        or meta.get("amount") is not None
        or meta.get("provider") in FINANCIAL_SOURCES
        or getattr(source, "value", source) in FINANCIAL_SOURCES
    )


def _local_model_name(model):
    # Ollama uses both explicit cloud tags and model-name suffixes for remote models.
    return (
        bool(model)
        and not model.lower().split("/")[-1].split(":")[0].endswith("-cloud")
        and not model.lower().endswith((":cloud", "-cloud"))
    )


def is_local_provider(provider):
    return (
        provider.name == "ollama"
        and _local_endpoint(provider.base_url)
        and _local_model_name(provider.model)
    )


def verify_ollama_weights(data):
    """Accept layer-derived metadata and reject forwarding on the trusted Ollama server."""
    denied = ProcessingPolicyError("The selected model could not be verified as local.")
    if not isinstance(data, dict) or any(
        data.get(key) not in (None, "") for key in ("remote_model", "remote_host")
    ):
        raise denied
    info, details = data.get("model_info"), data.get("details")
    if not isinstance(info, dict) or not isinstance(details, dict):
        raise denied
    architecture = info.get("general.architecture")
    parameters = info.get("general.parameter_count")
    if (
        details.get("format") not in ("gguf", "safetensors")
        or not isinstance(architecture, str)
        or not architecture.strip()
        or type(parameters) is not int
        or parameters <= 0
    ):
        raise denied


async def _ollama_show(cfg):
    base = cfg.base_url.rstrip("/").removesuffix("/v1")
    async with (
        httpx.AsyncClient(timeout=5, follow_redirects=False, trust_env=False) as client,
        client.stream(
            "POST",
            base + "/api/show",
            json={"model": cfg.model},
            headers={"Authorization": "Bearer " + cfg.api_key} if cfg.api_key else {},
        ) as response,
    ):
        response.raise_for_status()
        raw = bytearray()
        async for block in response.aiter_bytes():
            raw.extend(block)
            if len(raw) > 1024 * 1024:
                raise ValueError("Model metadata exceeds the limit.")
        return json.loads(raw)


def verify_model_role(data, role):
    import re

    caps = data.get("capabilities")
    if not isinstance(caps, list) or not all(isinstance(c, str) for c in caps):
        raise ProcessingPolicyError("The selected local model did not declare its capabilities.")
    if role == "decision":
        size = re.search(r"(?m)^num_ctx\s+(\d+)\s*$", str(data.get("parameters", "")))
        supported = "decision" in caps and bool(
            size and int(size[1]) == settings.understanding_classifier_context
        )
    elif role == "extraction":
        template = data.get("template") or ""
        supported = (
            "completion" in caps
            and isinstance(template, str)
            and all(token in template.lower() for token in ('"template"', '"instructions"'))
        )
    else:
        supported = role == "general" and {"completion", "tools"}.issubset(caps)
    if not supported:
        raise ProcessingPolicyError("The selected local model does not implement this role.")


async def attest_local_model(cfg, *, role=None):
    """Probe the exact alias immediately before inference, without sending source text."""
    if not is_local_provider(cfg):
        raise ProcessingPolicyError("This operation requires a verified local Ollama model.")
    settings.check_endpoint_key(cfg.base_url, cfg.api_key)
    try:
        data = await _ollama_show(cfg)
        verify_ollama_weights(data)
        if role:
            verify_model_role(data, role)
    except (ValueError, httpx.HTTPError, TimeoutError, RecursionError):
        raise ProcessingPolicyError("The selected model could not be verified as local.") from None


def require_local_embedding():
    if not (
        _local_endpoint(settings.embedding_base_url)
        and _local_model_name(settings.embedding_model)
    ):
        raise ProcessingPolicyError("This source requires a local model for embeddings.")


def require_processing_policy(meta):
    """Fail before inference if a local-only source would use a hosted endpoint."""
    if not is_restricted(meta):
        return
    require_local_embedding()
    endpoints = [settings.llm_ollama_base_url]
    if settings.understanding_enabled:
        endpoints.append(settings.understanding_base_url)
    if not all(map(_local_endpoint, endpoints)):
        raise ProcessingPolicyError(
            "This source requires local model endpoints. Update backend model settings."
        )


async def require_document_context(document_ids, provider):
    """Check all source participants before a server sends corpus context to a model."""
    if is_local_provider(provider):
        return
    if await document_context_is_restricted(document_ids):
        raise ProcessingPolicyError(
            "Some sources require a local model. Select a local model to use this content."
        )


def finance_clearance(label):
    """Uncertain, missing and partially classified inputs retain local processing."""
    return (
        isinstance(label, dict)
        and label.get("calibration") != "provisional_0.5"
        and label.get("decision") == "absent"
        and label.get("coverage_complete") is True
        and not label.get("declared")
        and type(label.get("probability")) in (int, float)
        and 0 <= label["probability"] <= 0.2
    )


async def local_screen(text):
    """Check every window locally before an automatic job may use a hosted model."""
    from lucid.understanding.evaluate import windows
    from lucid.understanding.registry import definitions
    from lucid.understanding.runtime import LocalRuntime, RuntimeFailure
    from lucid.understanding.validation import probabilities

    # Bound preflight cost. Oversized/unavailable inputs stay on local models.
    if not settings.understanding_enabled or not text.strip() or len(text.encode()) > 48000:
        return False
    from lucid.model_routing import CLASSIFIER, native

    # Privacy thresholds are calibrated for the operator's native model.
    runtime = LocalRuntime(routes={CLASSIFIER: native(CLASSIFIER)}, local_only=True)
    spec = definitions()["finance"]
    try:
        await runtime.check_classifier()
        for window in windows(text, min(12000, 3 * settings.understanding_classifier_context)):
            score = probabilities(await runtime.classify(window["text"], [spec]), ["finance"])[
                "finance"
            ]
            if score > 0.2:
                return False
        return True
    except (RuntimeFailure, ValueError, KeyError, TypeError):
        return False


async def document_context_is_restricted(document_ids, *, session=None, require_clearance=True):
    from lucid.db import async_session

    ids = {_document_id(value) for value in document_ids}
    if None in ids:
        return True
    if not ids:
        return False
    if session is None:
        async with async_session() as owned:
            return await document_context_is_restricted(
                ids, session=owned, require_clearance=require_clearance
            )
    return ids != await cleared_document_ids(session, ids, require_clearance=require_clearance)


async def cleared_document_ids(session, ids, *, require_clearance=True):
    """Return only positively admitted documents using the same policy as Chat context."""
    from sqlalchemy import select

    from lucid.models.knowledge import (
        CorrectionDecision,
        CorrectionOperation,
        Document,
        EffectiveCategory,
        EvidenceVersion,
        Source,
        Stream,
        UnderstandingRun,
    )

    latest = (
        select(UnderstandingRun.report["classification"]["labels"]["finance"])
        .where(
            UnderstandingRun.document_id == Document.id,
            UnderstandingRun.evidence_generation == Document.evidence_generation,
        )
        .order_by(UnderstandingRun.created_at.desc(), UnderstandingRun.id.desc())
        .limit(1)
        .correlate(Document)
        .scalar_subquery()
    )
    known_finance = (
        select(EffectiveCategory.document_id)
        .where(
            EffectiveCategory.document_id == Document.id,
            EffectiveCategory.selected.is_(True),
            EffectiveCategory.evidence_generation == Document.evidence_generation,
            EffectiveCategory.class_id == "finance",
        )
        .exists()
    )
    # Old chat citations lack generation ids. Retain protection if any version
    # was marked financial, even after a new input or an undone correction.
    prior_finance = (
        select(UnderstandingRun.id)
        .where(
            UnderstandingRun.document_id == Document.id,
            (
                UnderstandingRun.report["classification"]["labels"]["finance"]["decision"].astext
                == "selected"
            )
            | UnderstandingRun.report["selected_classes"].contains(["finance"]),
        )
        .exists()
    )
    user_finance = (
        select(CorrectionDecision.id)
        .join(CorrectionOperation, CorrectionOperation.decision_id == CorrectionDecision.id)
        .where(
            CorrectionDecision.document_id == Document.id,
            CorrectionOperation.kind == "categories",
            CorrectionOperation.payload.contains({"finance": True}),
        )
        .exists()
    )
    declared_finance = (
        select(EvidenceVersion.id)
        .where(
            EvidenceVersion.document_id == Document.id,
            EvidenceVersion.payload["declared_classes"].contains(["finance"])
            | EvidenceVersion.payload["structured"].has_key("amount"),
        )
        .exists()
    )
    rows = (
        await session.execute(
            select(
                Document.id,
                Document.source_meta,
                Source.name,
                Stream.kind,
                known_finance | prior_finance | user_finance,
                latest,
                declared_finance,
            )
            .join(Source, Source.id == Document.source_id)
            .outerjoin(Stream, Stream.id == Document.stream_id)
            .where(Document.id.in_(ids))
        )
    ).all()
    return {
        ident
        for ident, meta, source, kind, confirmed, label, declared in rows
        if not (
            is_restricted(meta, source)
            or is_restricted({}, kind)
            or confirmed
            or declared
            or (label or {}).get("decision") == "selected"
            or (require_clearance and not finance_clearance(label))
        )
    }


def _document_id(value):
    import uuid

    try:
        return uuid.UUID(str(value))
    except ValueError:
        return None

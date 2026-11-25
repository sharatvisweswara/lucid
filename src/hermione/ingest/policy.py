"""Source-declared processing restrictions, shared by every input adapter."""

import ipaddress
from urllib.parse import urlsplit

from hermione.config import settings


class ProcessingPolicyError(ValueError):
    """A source's processing restriction needs a user-visible settings correction."""


def _local_endpoint(url):
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    if parsed.scheme not in {"http", "https"} or parsed.username or parsed.password:
        return False
    if host in {"localhost", "host.docker.internal", "host.containers.internal", "ollama"}:
        return True
    try:
        address = ipaddress.ip_address(host)
        return address.is_loopback or (address.is_private and not address.is_unspecified)
    except ValueError:
        return False


def require_processing_policy(meta):
    """Fail before inference if a local-only source would use a hosted endpoint."""
    if meta.get("processing_policy") != "local_only":
        return
    endpoints = [settings.embedding_base_url, settings.llm_ollama_base_url]
    if settings.understanding_enabled:
        endpoints.append(settings.understanding_base_url)
    if settings.llm_provider != "ollama" or not all(map(_local_endpoint, endpoints)):
        raise ProcessingPolicyError(
            "This source requires local model endpoints. Update backend model settings."
        )


async def require_document_context(document_ids, provider):
    """Check all source participants before a server sends corpus context to a model."""
    if provider.name == "ollama" and _local_endpoint(provider.base_url):
        return
    from sqlalchemy import select

    from hermione.db import async_session
    from hermione.models.knowledge import Document

    ids = {uuid_value for value in document_ids if (uuid_value := _document_id(value))}
    if not ids:
        return
    async with async_session() as session:
        metadata = (
            await session.scalars(select(Document.source_meta).where(Document.id.in_(ids)))
        ).all()
    if any((meta or {}).get("processing_policy") == "local_only" for meta in metadata):
        raise ProcessingPolicyError(
            "Some sources require a local model. Select a local model to use this content."
        )


def _document_id(value):
    import uuid

    try:
        return uuid.UUID(str(value))
    except ValueError:
        return None

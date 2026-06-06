"""Generate embeddings via an OpenAI-compatible API (Ollama, OpenRouter, etc.)."""

import logging

from openai import AsyncOpenAI

from hermione.config import settings

log = logging.getLogger(__name__)

_client: AsyncOpenAI | None = None


def _get_client() -> AsyncOpenAI:
    global _client
    if _client is None:
        _client = AsyncOpenAI(
            base_url=settings.embedding_base_url,
            api_key=settings.embedding_api_key,
        )
    return _client


async def embed_texts(texts: list[str]) -> list[list[float]]:
    """Generate embeddings for a batch of texts."""
    if not texts:
        return []

    client = _get_client()
    resp = await client.embeddings.create(
        model=settings.embedding_model,
        input=texts,
    )
    return [item.embedding for item in resp.data]


async def embed_query(text: str) -> list[float]:
    """Generate an embedding for a single query string."""
    results = await embed_texts([text])
    return results[0]

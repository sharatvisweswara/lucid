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
            max_retries=0,
        )
    return _client


async def embed_texts(texts: list[str], *, interactive: bool = False) -> list[list[float]]:
    """Generate embeddings for a list of texts, one at a time.

    Ollama's embeddings endpoint can reject batched inputs that
    individually fit the context window, so we embed sequentially.
    """
    if not texts:
        return []

    client = _get_client()
    embeddings: list[list[float]] = []
    for text in texts:
        from hermione.understanding.admission import model_slot

        async with model_slot(interactive=interactive):
            resp = await client.embeddings.create(model=settings.embedding_model, input=text)
        embeddings.append(resp.data[0].embedding)
    return embeddings


async def embed_query(text: str) -> list[float]:
    """Generate an embedding for a single query string."""
    results = await embed_texts([text], interactive=True)
    return results[0]

"""Generate embeddings via an OpenAI-compatible API (Ollama, OpenRouter, etc.)."""

import logging

import httpx
from openai import AsyncOpenAI

from lucid.config import LLMProviderConfig, settings
from lucid.ingest.policy import require_local_embedding
from lucid.pipeline_models import requires_local

log = logging.getLogger(__name__)


def _get_client(http_client) -> AsyncOpenAI:
    settings.check_endpoint_key(settings.embedding_base_url, settings.embedding_api_key)
    return AsyncOpenAI(
        base_url=settings.embedding_base_url,
        api_key=settings.embedding_api_key,
        max_retries=0,
        http_client=http_client,
    )


async def embed_texts(texts: list[str], *, interactive: bool = False) -> list[list[float]]:
    """Generate embeddings for a list of texts, one at a time.

    Ollama's embeddings endpoint can reject batched inputs that
    individually fit the context window, so we embed sequentially.
    """
    if not texts:
        return []

    if requires_local():
        require_local_embedding()
    else:
        from lucid.ingest.policy import ProcessingPolicyError
        from lucid.pipeline_models import cleared_input

        try:
            require_local_embedding()
        except ProcessingPolicyError:
            if not await cleared_input("\n\n".join(texts)):
                raise ProcessingPolicyError(
                    "This input requires a local embedding model."
                ) from None
    from lucid.ingest.policy import attest_local_model, is_local_provider

    cfg = LLMProviderConfig(
        name="ollama",
        kind="openai_like",
        base_url=settings.embedding_base_url,
        api_key=settings.embedding_api_key,
        model=settings.embedding_model,
    )
    if is_local_provider(cfg):
        await attest_local_model(cfg)
    async with httpx.AsyncClient(trust_env=False, follow_redirects=False) as http_client:
        client = _get_client(http_client)
        embeddings: list[list[float]] = []
        for text in texts:
            from lucid.understanding.admission import model_slot

            async with model_slot(interactive=interactive):
                resp = await client.embeddings.create(model=settings.embedding_model, input=text)
            embeddings.append(resp.data[0].embedding)
    return embeddings


async def embed_query(text: str) -> list[float]:
    """Generate an embedding for a single query string."""
    results = await embed_texts([text], interactive=True)
    return results[0]

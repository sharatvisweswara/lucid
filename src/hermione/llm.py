"""LLM interactions via an OpenAI-compatible API (Ollama, OpenRouter, etc.)."""

import logging

from openai import AsyncOpenAI

from hermione.config import settings

log = logging.getLogger(__name__)

_client: AsyncOpenAI | None = None


def _get_client() -> AsyncOpenAI:
    global _client
    if _client is None:
        _client = AsyncOpenAI(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
            timeout=120.0,
        )
    return _client


_THINKING_MODELS = ("qwen", "deepseek")


def _has_thinking_mode(model: str) -> bool:
    """Check if the model defaults to a thinking/reasoning mode."""
    return any(prefix in model.lower() for prefix in _THINKING_MODELS)


async def answer(question: str, context_chunks: list[tuple[str, str]]) -> str:
    """Answer a question using retrieved context chunks.

    context_chunks is a list of (title, content) pairs.
    """
    client = _get_client()

    prefix = "/no_think\n" if _has_thinking_mode(settings.llm_model) else ""
    context = "\n\n---\n\n".join(
        f"[{title}]\n{content}" for title, content in context_chunks
    )

    resp = await client.chat.completions.create(
        model=settings.llm_model,
        messages=[
            {
                "role": "system",
                "content": (
                    f"{prefix}"
                    "Answer the user's question based on the provided context. "
                    "Cite which source(s) you drew from. "
                    "If the context doesn't contain enough information, say so. "
                    "Be concise."
                ),
            },
            {
                "role": "user",
                "content": f"Context:\n\n{context}\n\nQuestion: {question}",
            },
        ],
        temperature=0.3,
        max_tokens=1024,
    )
    return resp.choices[0].message.content or ""


async def summarize(text: str, title: str = "") -> str:
    """Generate a summary with key takeaways for the given text."""
    client = _get_client()

    prefix = "/no_think\n" if _has_thinking_mode(settings.llm_model) else ""
    prompt = (
        f"{prefix}"
        "Summarize the following document concisely. "
        "Produce a short summary paragraph followed by up to 5 key takeaways as a bulleted list. "
        "Use markdown formatting. Be brief. "
        "Start directly with the summary — no preamble, no introductory sentence.\n\n"
    )
    if title:
        prompt += f"Title: {title}\n\n"
    prompt += text[:12000]

    resp = await client.chat.completions.create(
        model=settings.llm_model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.3,
        max_tokens=1024,
    )
    return resp.choices[0].message.content or ""

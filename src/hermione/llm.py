"""LLM interactions via an OpenAI-compatible API (Ollama, OpenRouter, etc.)."""

import json
import logging
import re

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


_VALID_ENTITY_TYPES = frozenset(
    {"person", "organization", "project", "product", "topic", "concept", "location", "event"}
)


def _parse_entity_json(content: str) -> list[dict]:
    """Parse LLM entity extraction output defensively. Returns list of entity dicts."""
    content = content.strip()
    # Strip markdown code fences
    if "```" in content:
        content = re.sub(r"^```(?:json)?\s*\n?", "", content, flags=re.MULTILINE)
        content = re.sub(r"\n?```\s*$", "", content, flags=re.MULTILINE)
        content = content.strip()
    # Find the first JSON object in the response
    start = content.find("{")
    end = content.rfind("}")
    if start == -1 or end == -1:
        log.warning("no JSON object found in entity extraction response")
        return []
    try:
        data = json.loads(content[start : end + 1])
    except json.JSONDecodeError:
        log.warning("failed to parse entity JSON: %r", content[:300])
        return []
    entities = data.get("entities", [])
    if not isinstance(entities, list):
        return []
    result = []
    for e in entities:
        if not isinstance(e, dict):
            continue
        name = str(e.get("name", "")).strip()
        etype = str(e.get("type", "")).strip().lower()
        if not name or etype not in _VALID_ENTITY_TYPES:
            continue
        result.append(
            {
                "name": name,
                "type": etype,
                "description": str(e["description"]).strip() if e.get("description") else None,
            }
        )
    return result


async def extract_entities(text: str, title: str = "") -> list[dict]:
    """Extract named entities from document text.

    Returns a list of dicts with keys: name, type, description.
    Entity types are one of: person, organization, project, product,
    topic, concept, location, event.

    Uses the LLM to extract entities and parses the JSON response
    defensively — malformed output yields an empty list rather than
    raising.
    """
    client = _get_client()
    prefix = "/no_think\n" if _has_thinking_mode(settings.llm_model) else ""

    prompt = (
        f"{prefix}"
        "Extract named entities from the following text. "
        "Return a JSON object with an 'entities' array. "
        "Each item must have: name (string), type (one of: person, organization, project, "
        "product, topic, concept, location, event), description (brief string or null). "
        "Include only significant entities explicitly mentioned. Limit to 20 entities. "
        "Return ONLY the JSON object, no other text.\n\n"
        'Example: {"entities": [{"name": "OpenAI", "type": "organization", '
        '"description": "AI research company"}]}\n\n'
    )
    if title:
        prompt += f"Title: {title}\n\n"
    prompt += f"Text:\n{text[:8000]}"

    resp = await client.chat.completions.create(
        model=settings.llm_model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.1,
        max_tokens=1024,
    )
    raw = resp.choices[0].message.content or ""
    entities = _parse_entity_json(raw)
    log.debug("extracted %d entities from %r", len(entities), title or text[:40])
    return entities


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

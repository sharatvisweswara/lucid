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
    context = "\n\n---\n\n".join(f"[{title}]\n{content}" for title, content in context_chunks)

    resp = await client.chat.completions.create(
        model=settings.llm_model,
        messages=[
            {
                "role": "system",
                "content": (
                    f"{prefix}"
                    "Answer the user's question based only on the provided context. "
                    "If the context doesn't contain enough information, say so. "
                    "Be concise. Start directly with the answer — no preamble."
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
    {"person", "organization", "project", "product", "location", "event"}
)
_VALID_ENTITY_TYPE_LIST = ", ".join(sorted(_VALID_ENTITY_TYPES))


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
    location, event.

    Uses the LLM to extract entities and parses the JSON response
    defensively — malformed output yields an empty list rather than
    raising.
    """
    client = _get_client()
    prefix = "/no_think\n" if _has_thinking_mode(settings.llm_model) else ""

    prompt = (
        f"{prefix}"
        "Extract stable named entities from the following text. "
        "Return a JSON object with an 'entities' array. "
        f"Each item must have: name (string), type (one of: {_VALID_ENTITY_TYPE_LIST}), "
        "description (brief string or null). "
        "Extract only entities explicitly mentioned in the text. "
        "Keep only named things that would be useful as stable graph nodes or "
        "search filters across multiple documents. "
        "Prefer proper nouns and canonical named things. "
        "Do not infer entities not written in the document. "
        "Do not include generic topics, abstract concepts, roles without names, "
        "field names, variable names, class names, API parameters, error codes, "
        "status values, numbers, dates, percentages, branch names, file names, "
        "section headings, or boilerplate text. "
        "Do not include technologies, libraries, tools, or programming languages "
        "unless the document treats them as a primary named subject. "
        "Do not include usernames, handles, IDs, or code symbols unless the "
        "document is specifically about that named account or artifact. "
        "Prefer fewer, higher-quality entities. It is better to return 3 strong "
        "entities than 15 weak ones. Limit to 12 entities. "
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


_TITLE_PROMPT = (
    "Produce a document title. "
    "Rules: at least three words, at most ten words, title case, no subtitle, "
    "no trailing punctuation. "
    "The title must explicitly name the primary subject — a condition, person, "
    "product, topic, or event — even if that costs extra words. "
    "If the document has a reference identifier (invoice number, report code, "
    "case number, etc.), preserve it in the title. "
    "The summary is the authority on content; the hint is supplementary context only. "
    "Return ONLY the title — no explanation, no preamble.\n"
    "Example: a paper about type 2 diabetes risk from sugary drinks → "
    '"Diabetes and Cardiovascular Risk from Sugar-Sweetened Beverages"\n\n'
)


async def derive_title(summary: str, hint: str = "") -> str:
    """Derive a clean document title from its summary.

    hint is the raw filename stem or URL — supplementary context only.
    """
    client = _get_client()
    prefix = "/no_think\n" if _has_thinking_mode(settings.llm_model) else ""
    prompt = f"{prefix}{_TITLE_PROMPT}"
    if hint:
        prompt += f"Hint: {hint}\n\n"
    prompt += f"Summary:\n{summary[:4000]}"

    resp = await client.chat.completions.create(
        model=settings.llm_model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.2,
        max_tokens=64,
    )
    result = (resp.choices[0].message.content or "").strip().strip('"').strip()
    return result or hint or "Untitled"


async def derive_titles(items: list[tuple[str, str]]) -> list[str]:
    """Batch-derive document titles in a single LLM call.

    items is a list of (summary, hint) pairs. Returns titles in the same order.
    """
    if not items:
        return []
    client = _get_client()
    prefix = "/no_think\n" if _has_thinking_mode(settings.llm_model) else ""

    numbered = "\n\n".join(
        f"[{i}]\nHint: {hint}\nSummary: {summary[:800]}" for i, (summary, hint) in enumerate(items)
    )
    prompt = (
        f"{prefix}{_TITLE_PROMPT}"
        "Process each numbered entry below. "
        "Return ONLY a JSON object mapping each index (as a string) to its title (2–7 words). "
        "No text outside the JSON. No long titles.\n"
        'Example: {"0": "Machine Learning Basics", "1": "Climate Change Report 2024"}\n\n'
        f"{numbered}"
    )

    resp = await client.chat.completions.create(
        model=settings.llm_model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.1,
        max_tokens=len(items) * 20 + 64,
    )
    raw = (resp.choices[0].message.content or "").strip()
    if "```" in raw:
        raw = re.sub(r"^```(?:json)?\s*\n?", "", raw, flags=re.MULTILINE)
        raw = re.sub(r"\n?```\s*$", "", raw, flags=re.MULTILINE)
        raw = raw.strip()
    try:
        data = json.loads(raw)
        return [
            str(data.get(str(i), hint or "Untitled")).strip().strip('"') or hint or "Untitled"
            for i, (_, hint) in enumerate(items)
        ]
    except json.JSONDecodeError:
        log.warning("failed to parse derive_titles response: %r", raw[:300])
        return [hint or "Untitled" for _, hint in items]


async def clean_email_markdown(text: str, title: str = "") -> str:
    """Rewrite extracted email markdown into a concise, readable canonical body."""
    client = _get_client()
    prefix = "/no_think\n" if _has_thinking_mode(settings.llm_model) else ""
    prompt = (
        f"{prefix}"
        "You clean email bodies for a private knowledge base.\n\n"
        "Goal: produce a clean, readable Markdown version of the important parts "
        "of the email.\n\n"
        "Rules:\n"
        "- Preserve sender-stated facts, requests, dates, decisions, action items, "
        "and important links.\n"
        "- Remove confidentiality notices, legal disclaimers, unsubscribe blocks, "
        "tracking pixels, "
        "image placeholders, social footers, repeated navigation, and quoted boilerplate.\n"
        "- Shorten links by removing obvious tracking parameters when the base URL "
        "remains meaningful.\n"
        "- Keep useful links as Markdown links with human labels.\n"
        "- Do not summarize away concrete details. Do not invent context.\n"
        "- Return only Markdown. No preamble, no code fence.\n\n"
    )
    if title:
        prompt += f"Subject: {title}\n\n"
    prompt += f"Email markdown:\n{text[:12000]}"

    resp = await client.chat.completions.create(
        model=settings.llm_model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.1,
        max_tokens=4096,
    )
    cleaned = (resp.choices[0].message.content or "").strip()
    cleaned = re.sub(r"^```(?:markdown|md)?\s*|\s*```$", "", cleaned, flags=re.DOTALL).strip()
    return cleaned


class SummaryResult:
    """Holds both the one-sentence summary and the full abstract.

    Either field may be ``None``:
    - Both ``None``: document too short to need summarising.
    - ``summary`` only: medium-length document; an abstract would add no value.
    - Both set: long document with a full abstract.
    """

    __slots__ = ("summary", "abstract")

    def __init__(self, summary: str | None, abstract: str | None) -> None:
        self.summary = summary
        self.abstract = abstract


# Documents shorter than this many characters carry their own meaning —
# an LLM summary adds nothing.
_SHORT_SKIP = 300

# Documents shorter than this only warrant a one-sentence summary; a
# multi-paragraph abstract would just pad out sparse content.
_ABSTRACT_MIN = 2500

_COMMON_RULES = (
    "Rules:\n"
    "- Start directly with the subject matter. Do not open with "
    '"This document", "This PR", "This note", "This article", '
    '"This commit", or any equivalent meta-phrase.\n'
    "- Use only information stated in the document. "
    "Do not infer, speculate, or add context not present in the text.\n"
)


async def summarize(text: str, title: str = "") -> SummaryResult:
    """Generate a summary for *text*, scaling depth to document length.

    Short documents (< ``_SHORT_SKIP`` chars) return ``SummaryResult(None, None)``.
    Medium documents get a one-sentence ``summary`` only.
    Long documents get both ``summary`` and a multi-paragraph ``abstract``.
    """
    if len(text) < _SHORT_SKIP:
        return SummaryResult(summary=None, abstract=None)

    client = _get_client()
    prefix = "/no_think\n" if _has_thinking_mode(settings.llm_model) else ""
    needs_abstract = len(text) >= _ABSTRACT_MIN

    if needs_abstract:
        prompt = (
            f"{prefix}"
            "You are a knowledge-base assistant. Summarize the following document in two ways.\n\n"
            'Return a JSON object with exactly two keys: "summary" and "abstract".\n\n'
            '"summary": One sentence, at most 30 words. The single most important idea.\n\n'
            '"abstract": Valid Markdown intended to render directly in a '
            "reader UI. Start with a short "
            "abstract paragraph (3-5 sentences). Then add a blank line and 3-5 key takeaways as a "
            'Markdown bulleted list. Preserve source links as real Markdown links like '
            '"[label](https://example.com)" when the document includes URLs.\n\n'
            f"{_COMMON_RULES}\n"
            "Output only the JSON object — no markdown fences, no extra text.\n\n"
        )
    else:
        prompt = (
            f"{prefix}"
            "You are a knowledge-base assistant. "
            "Write a one-sentence summary of the following document.\n\n"
            f"{_COMMON_RULES}"
            "- At most 30 words.\n\n"
            'Return only a JSON object with one key: {"summary": "..."}. '
            "No markdown fences. No extra text.\n\n"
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
    raw = (resp.choices[0].message.content or "").strip()
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.DOTALL).strip()

    try:
        data = json.loads(raw)
        summary = str(data.get("summary", "")).strip() or None
        abstract = str(data.get("abstract", "")).strip() or None if needs_abstract else None
    except (json.JSONDecodeError, AttributeError):
        log.warning("summarize: failed to parse JSON response, falling back to raw text")
        if needs_abstract:
            abstract = raw or None
            summary = _first_sentence(raw) or None
        else:
            summary = raw or None
            abstract = None

    return SummaryResult(summary=summary, abstract=abstract)


def _first_sentence(text: str) -> str:
    """Extract the first sentence from a block of text."""
    stripped = text.lstrip("#- \t\n")
    for sep in (". ", ".\n", "! ", "!\n", "? ", "?\n"):
        idx = stripped.find(sep)
        if idx != -1:
            return stripped[: idx + 1].strip()
    first_line = stripped.split("\n")[0].strip()
    return first_line[:300] if first_line else stripped[:300]

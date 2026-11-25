"""Agno-backed agent wrapper for Hermione chat."""

import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass
from time import perf_counter
from typing import Any, Literal

from hermione.chat.prompts import INSTRUCTIONS
from hermione.chat.tools import ToolEvidenceCollector, build_tools
from hermione.config import settings

_TRANSCRIPT_MESSAGES = 12
_TRANSCRIPT_CHAR_BUDGET = 6000
_DEFAULT_MODEL_TIMEOUT_SECONDS = 300.0
_THINKING_MODELS = ("qwen", "deepseek")

log = logging.getLogger(__name__)


@dataclass
class ChatAgentMessage:
    role: str
    content: str
    source_document_ids: tuple[str, ...] = ()


@dataclass
class ChatAgentResult:
    content: str
    citation_document_ids: list[str]
    tool_trace: list[dict]
    total_tokens: int | None = None


@dataclass
class ChatAgentStreamUpdate:
    kind: Literal[
        "thinking_started",
        "model_request_started",
        "thinking_delta",
        "tool_call_started",
        "tool_call_completed",
        "tool_call_failed",
        "assistant_delta",
        "completed",
    ]
    content: str | None = None
    tool_name: str | None = None
    tool_args: dict[str, Any] | None = None
    returned_document_ids: list[str] | None = None
    result: ChatAgentResult | None = None


def _build_model():
    provider = settings.chat_llm_provider_config
    if provider.kind == "openrouter":
        try:
            from agno.models.openrouter import OpenRouter
        except ImportError as exc:
            raise RuntimeError(
                "Agno OpenRouter support is unavailable. Reinstall project dependencies."
            ) from exc

        return OpenRouter(id=provider.model, api_key=provider.api_key)

    try:
        from agno.models.openai.like import OpenAILike
    except ImportError as exc:
        raise RuntimeError(
            "Agno is not installed. Add the 'agno' dependency before using chat."
        ) from exc

    # Hermione already treats Ollama as an OpenAI-compatible endpoint at /v1.
    # Using OpenAILike avoids Agno's separate `ollama` Python dependency.
    return OpenAILike(
        id=provider.model,
        api_key=provider.api_key,
        base_url=provider.base_url,
        timeout=provider.timeout_seconds or _DEFAULT_MODEL_TIMEOUT_SECONDS,
        max_retries=0,
    )


def _has_thinking_mode(model: str) -> bool:
    return any(prefix in model.lower() for prefix in _THINKING_MODELS)


def _render_transcript(messages: list[ChatAgentMessage]) -> str:
    lines: list[str] = []
    used = 0
    for message in messages[-_TRANSCRIPT_MESSAGES:]:
        role = "User" if message.role == "user" else "Assistant"
        content = message.content.strip()
        if not content:
            continue
        block = f"{role}: {content}"
        remaining = _TRANSCRIPT_CHAR_BUDGET - used
        if remaining <= 0:
            break
        if len(block) > remaining:
            block = block[: remaining - 1].rstrip() + "…"
        lines.append(block)
        used += len(block) + 1
    return "\n".join(lines)


def _build_run_prompt(transcript: str, message: str, *, allow_thinking: bool = False) -> str:
    model = settings.chat_llm_provider_config.model
    prefix = "/no_think\n" if not allow_thinking and _has_thinking_mode(model) else ""
    if transcript:
        return f"{prefix}Conversation so far:\n{transcript}\n\nNew user message:\n{message}\n"
    return f"{prefix}User message:\n{message}\n"


def _tool_name(tool_execution) -> str:
    if tool_execution is None:
        return "unknown"
    return getattr(tool_execution, "tool_name", None) or getattr(tool_execution, "name", "unknown")


def _tool_args(tool_execution):
    if tool_execution is None:
        return None
    return getattr(tool_execution, "tool_args", None)


def _latest_returned_document_ids(
    collector: ToolEvidenceCollector,
    tool_name: str,
) -> list[str]:
    for item in reversed(collector.tool_trace):
        if item.get("tool_name") == tool_name:
            return list(item.get("returned_document_ids", []))
    return []


async def stream_chat_turn(
    *,
    conversation_id: str,
    messages: list[ChatAgentMessage],
    allow_thinking: bool = False,
) -> AsyncIterator[ChatAgentStreamUpdate]:
    from hermione.understanding.admission import model_slot

    async with model_slot(interactive=True):
        async for update in _stream_chat_turn_unlocked(
            conversation_id=conversation_id, messages=messages, allow_thinking=allow_thinking
        ):
            yield update


async def _stream_chat_turn_unlocked(
    *,
    conversation_id: str,
    messages: list[ChatAgentMessage],
    allow_thinking: bool = False,
) -> AsyncIterator[ChatAgentStreamUpdate]:
    """Run one agent turn and stream normalized Hermione chat updates."""

    from agno.agent import RunEvent

    if not messages or messages[-1].role != "user":
        raise ValueError("The final transcript message must be a user message.")

    from hermione.ingest.policy import require_document_context

    await require_document_context(
        (document_id for message in messages for document_id in message.source_document_ids),
        settings.chat_llm_provider_config,
    )

    collector = ToolEvidenceCollector()
    prompt = _build_run_prompt(
        _render_transcript(messages[:-1]),
        messages[-1].content,
        allow_thinking=allow_thinking,
    )
    prompt_chars = len(prompt)
    provider = settings.chat_llm_provider_config
    timeout_seconds = provider.timeout_seconds or _DEFAULT_MODEL_TIMEOUT_SECONDS
    log.info(
        "chat run %s preparing agent prompt_chars=%d transcript_messages=%d model=%s base_url=%s",
        conversation_id,
        prompt_chars,
        len(messages),
        provider.model,
        provider.base_url,
    )

    try:
        from agno.agent import Agent
    except ImportError as exc:
        log.exception("chat run %s failed before dispatch: agno import failed", conversation_id)
        raise RuntimeError(
            "Agno is not installed. Add the 'agno' dependency before using chat."
        ) from exc

    agent = Agent(
        model=_build_model(),
        tools=build_tools(collector),
        instructions=INSTRUCTIONS,
        markdown=True,
    )

    started_at = perf_counter()
    accumulated_content: list[str] = []
    completed_content: str | None = None
    total_tokens: int | None = None

    response_stream: AsyncIterator = agent.arun(
        prompt,
        user_id="local-user",
        session_id=conversation_id,
        stream=True,
        stream_events=True,
    )
    log.info("chat run %s dispatching agent", conversation_id)
    try:
        async for event in response_stream:
            event_name = getattr(event, "event", "")

            if event_name == RunEvent.run_started.value:
                log.info(
                    "chat run %s started model=%s provider=%s",
                    conversation_id,
                    getattr(event, "model", None),
                    getattr(event, "model_provider", None),
                )
            elif event_name == RunEvent.model_request_started.value:
                log.info(
                    "chat run %s model request started model=%s provider=%s timeout=%.1fs",
                    conversation_id,
                    getattr(event, "model", None),
                    getattr(event, "model_provider", None),
                    timeout_seconds,
                )
                yield ChatAgentStreamUpdate(kind="model_request_started")
            elif event_name == RunEvent.model_request_completed.value:
                log.info(
                    "chat run %s model request completed tokens=%s elapsed=%.2fs",
                    conversation_id,
                    getattr(event, "total_tokens", None),
                    perf_counter() - started_at,
                )
            elif event_name == RunEvent.tool_call_started.value:
                tool_name = _tool_name(getattr(event, "tool", None))
                tool_args = _tool_args(getattr(event, "tool", None))
                log.info(
                    "chat run %s tool started tool=%s args=%s",
                    conversation_id,
                    tool_name,
                    tool_args,
                )
                yield ChatAgentStreamUpdate(
                    kind="tool_call_started",
                    tool_name=tool_name,
                    tool_args=tool_args,
                )
            elif event_name == RunEvent.tool_call_completed.value:
                tool_name = _tool_name(getattr(event, "tool", None))
                tool_args = _tool_args(getattr(event, "tool", None))
                log.info(
                    "chat run %s tool completed tool=%s",
                    conversation_id,
                    tool_name,
                )
                yield ChatAgentStreamUpdate(
                    kind="tool_call_completed",
                    tool_name=tool_name,
                    tool_args=tool_args,
                    returned_document_ids=_latest_returned_document_ids(collector, tool_name),
                )
            elif event_name == RunEvent.tool_call_error.value:
                tool_name = _tool_name(getattr(event, "tool", None))
                tool_args = _tool_args(getattr(event, "tool", None))
                log.error(
                    "chat run %s tool failed tool=%s",
                    conversation_id,
                    tool_name,
                )
                yield ChatAgentStreamUpdate(
                    kind="tool_call_failed",
                    tool_name=tool_name,
                    tool_args=tool_args,
                )
            elif event_name == RunEvent.reasoning_started.value:
                log.info("chat run %s reasoning started", conversation_id)
                yield ChatAgentStreamUpdate(kind="thinking_started")
            elif event_name == RunEvent.reasoning_content_delta.value:
                chunk = getattr(event, "reasoning_content", None)
                if isinstance(chunk, str) and chunk:
                    yield ChatAgentStreamUpdate(kind="thinking_delta", content=chunk)
            elif event_name == RunEvent.reasoning_completed.value:
                log.info("chat run %s reasoning completed", conversation_id)
            elif event_name == RunEvent.run_content.value:
                chunk = getattr(event, "content", None)
                if isinstance(chunk, str) and chunk:
                    accumulated_content.append(chunk)
                    yield ChatAgentStreamUpdate(kind="assistant_delta", content=chunk)
            elif event_name == RunEvent.run_completed.value:
                content = getattr(event, "content", None)
                if isinstance(content, str) and content.strip():
                    completed_content = content.strip()
                metrics = getattr(event, "metrics", None)
                total_tokens = getattr(metrics, "total_tokens", None)
                log.info(
                    "chat run %s completed elapsed=%.2fs input_tokens=%s "
                    "output_tokens=%s total_tokens=%s",
                    conversation_id,
                    perf_counter() - started_at,
                    getattr(metrics, "input_tokens", None),
                    getattr(metrics, "output_tokens", None),
                    getattr(metrics, "total_tokens", None),
                )
            elif event_name == RunEvent.run_error.value:
                log.error(
                    "chat run %s failed error=%s type=%s",
                    conversation_id,
                    getattr(event, "content", None),
                    getattr(event, "error_type", None),
                )
    except Exception as exc:
        log.exception(
            "chat run %s model stream failed after %.2fs error=%s type=%s",
            conversation_id,
            perf_counter() - started_at,
            exc,
            type(exc).__name__,
        )
        raise

    content = completed_content or "".join(accumulated_content).strip()
    if not content:
        raise RuntimeError("Chat agent returned an empty response.")

    log.info(
        "chat run %s finished content_chars=%d tool_calls=%d citations=%d",
        conversation_id,
        len(content),
        len(collector.tool_trace),
        len(collector.document_ids),
    )
    yield ChatAgentStreamUpdate(
        kind="completed",
        result=ChatAgentResult(
            content=content,
            citation_document_ids=[str(document_id) for document_id in collector.document_ids],
            tool_trace=collector.tool_trace,
            total_tokens=total_tokens,
        ),
    )


async def run_chat_turn(
    *,
    conversation_id: str,
    messages: list[ChatAgentMessage],
) -> ChatAgentResult:
    """Run one agent turn against the recent transcript."""

    async for update in stream_chat_turn(
        conversation_id=conversation_id,
        messages=messages,
        allow_thinking=False,
    ):
        if update.kind == "completed":
            assert update.result is not None
            return update.result

    raise RuntimeError("Chat agent returned an empty response.")

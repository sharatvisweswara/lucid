"""Agno-backed agent wrapper for Lucid chat."""

import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from time import perf_counter
from typing import Any, Literal

from lucid.chat.prompts import INSTRUCTIONS
from lucid.chat.tools import ToolEvidenceCollector, build_tools, document_generations
from lucid.config import settings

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
    evidence_generations: dict[str, str | None] = field(default_factory=dict)
    displayed_citation_ids: tuple[str, ...] | None = None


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


def _build_model(provider=None, transport=None):
    from agno.models.openai.like import OpenAILike

    provider = provider or settings.chat_llm_provider_config
    if not provider.api_key.strip():
        raise ValueError("The model endpoint requires a configured credential")
    # All three backends speak Chat Completions. Supplying both the base and the
    # matching credential prevents adapter defaults from changing the destination.
    return OpenAILike(
        id=provider.model,
        api_key=provider.api_key,
        base_url=provider.base_url,
        timeout=provider.timeout_seconds or _DEFAULT_MODEL_TIMEOUT_SECONDS,
        max_retries=0,
        # New GPT Chat Completions models require non-reasoning mode when tools are supplied.
        **(
            {"reasoning_effort": "none"}
            if provider.name == "openai" and provider.model.startswith("gpt-5.6-")
            else {}
        ),
        **({"http_client": transport} if transport is not None else {}),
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


def _build_run_prompt(
    transcript: str, message: str, *, allow_thinking: bool = False, model: str | None = None
) -> str:
    model = model or settings.chat_llm_provider_config.model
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
    from uuid import UUID

    import httpx
    from sqlalchemy import select

    from lucid.db import async_session
    from lucid.model_routing import resolve_snapshot
    from lucid.models.knowledge import ChatConversation
    from lucid.understanding.admission import model_slot

    try:
        ident = UUID(conversation_id)
    except ValueError:
        ident = None
    profile = None
    if ident is not None:
        async with async_session() as db:
            profile = await db.scalar(
                select(ChatConversation.model_profile).where(ChatConversation.id == ident)
            )
    provider = resolve_snapshot(profile) if profile else settings.chat_llm_provider_config
    async with (
        model_slot(interactive=True),
        httpx.AsyncClient(
            follow_redirects=False,
            trust_env=False,
            timeout=provider.timeout_seconds or _DEFAULT_MODEL_TIMEOUT_SECONDS,
        ) as transport,
    ):
        async for update in _stream_chat_turn_unlocked(
            conversation_id=conversation_id,
            messages=messages,
            allow_thinking=allow_thinking,
            provider=provider,
            transport=transport,
        ):
            yield update


async def _stream_chat_turn_unlocked(
    *,
    provider,
    transport,
    conversation_id: str,
    messages: list[ChatAgentMessage],
    allow_thinking: bool = False,
) -> AsyncIterator[ChatAgentStreamUpdate]:
    """Run one agent turn and stream normalized Lucid chat updates."""

    from agno.agent import RunEvent

    if not messages or messages[-1].role != "user":
        raise ValueError("The final transcript message must be a user message.")

    from lucid.ingest.policy import require_document_context

    await require_document_context(
        (document_id for message in messages for document_id in message.source_document_ids),
        provider,
    )

    from lucid.ingest.policy import ProcessingPolicyError, attest_local_model, is_local_provider

    if is_local_provider(provider):
        await attest_local_model(provider)
    else:
        ids = {i for message in messages for i in message.source_document_ids}
        if ids:
            current = await document_generations(ids)
            # Older archived turns have no generation attestation. A later clean
            # classification cannot clear the historical excerpts in their transcript.
            if any(
                not message.evidence_generations.get(i)
                or message.evidence_generations[i] != current.get(i)
                for message in messages
                for i in message.source_document_ids
            ):
                raise ProcessingPolicyError("Earlier source evidence requires a local model.")

    collector = ToolEvidenceCollector()
    prompt = _build_run_prompt(
        _render_transcript(messages[:-1]),
        messages[-1].content,
        allow_thinking=allow_thinking,
        model=provider.model,
    )
    if not is_local_provider(provider):
        from lucid.ingest.policy import local_screen

        if not await local_screen(prompt):
            raise ProcessingPolicyError(
                "Choose a local model for this financial or unclassified conversation."
            )
    prompt_chars = len(prompt)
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
        telemetry=False,
        model=_build_model(provider, transport),
        tools=build_tools(
            collector,
            provider,
            [doc for message in messages for doc in message.source_document_ids],
        ),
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
                log.error("Chat provider reported a run error for %s", conversation_id)
                if not is_local_provider(provider):
                    raise RuntimeError(
                        "The selected hosted model could not complete this request."
                    )
    except Exception as exc:
        if not is_local_provider(provider):
            # Provider response bodies can echo caller text or credentials.
            raise RuntimeError(
                "The selected hosted model could not complete this request."
            ) from None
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

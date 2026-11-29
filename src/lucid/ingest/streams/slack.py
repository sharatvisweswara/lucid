"""Bounded Slack capture with source messages retained for shared understanding."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import secrets
import uuid
from base64 import urlsafe_b64decode, urlsafe_b64encode
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import httpx
from sqlalchemy import delete, select

from lucid.activity.recording import observe, outcome, sync
from lucid.config import settings
from lucid.db import async_session
from lucid.ingest.acquire import AcquiredContent
from lucid.ingest.service import update_document_source_meta
from lucid.models.knowledge import (
    Document,
    Stream,
    StreamKind,
    StreamMode,
    StreamTriageLedger,
    TriageDisposition,
)
from lucid.pipeline_models import current_provider, generation_parameters, own_http_client, routed
from lucid.streams.service import (
    disable_stream_immediately,
    record_stream_failure,
    record_stream_success,
    resolve_stream_secret,
    update_stream_cursor,
    upsert_stream_item,
)
from lucid.triage.service import write_ledger_entry
from lucid.understanding.evidence import TextPart

log = logging.getLogger(__name__)

_SLACK_API = "https://slack.com/api"
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_MENTION_RE = re.compile(r"<@([A-Z0-9]+)>")
_SUMMARY_PROMPT = """Summarize this Slack conversation for a private knowledge base.
Return ONLY JSON: {"summary": string, "labels": [string]}. The summary must be
at most 2,000 characters and contain concise facts, decisions, commitments,
open questions, and explicit Jira/GitHub references when present. Do not quote
messages, narrate message-by-message, invent attribution, or add information.
Allowed labels: decision, needs_reply, urgent, reference, informational,
promotional_or_noise.\n"""
_OAUTH_SCOPE = "channels:read,groups:read,channels:history,groups:history,users:read"


class SlackAPIError(RuntimeError):
    """A safe Slack API failure classification."""

    def __init__(self, code: str, *, retry_after: int | None = None):
        super().__init__(code)
        self.code = code
        self.retry_after = retry_after


@dataclass(frozen=True)
class SlackCandidate:
    external_id: str
    team_id: str
    channel_id: str
    root_ts: str
    reply_count: int
    source_version_hint: str


@dataclass(frozen=True)
class SlackSummary:
    text: str
    labels: list[str]


@dataclass(frozen=True)
class SlackOAuthExchange:
    token: str
    team_id: str
    team_name: str
    user_id: str


def _b64encode(data: bytes) -> str:
    return urlsafe_b64encode(data).decode().rstrip("=")


def _b64decode(value: str) -> bytes:
    return urlsafe_b64decode(value + "=" * (-len(value) % 4))


def slack_oauth_authorize_url() -> str:
    """Build a signed PKCE OAuth URL without persisting a bearer credential."""
    if not settings.slack_oauth_client_id or not settings.slack_oauth_client_secret:
        raise RuntimeError("Slack OAuth client configuration is missing")
    verifier = secrets.token_urlsafe(64)
    payload = {
        "v": 1,
        "iat": int(datetime.now(UTC).timestamp()),
        "verifier": verifier,
    }
    encoded = _b64encode(json.dumps(payload, separators=(",", ":")).encode())
    signature = hmac.new(
        settings.slack_oauth_client_secret.encode(), encoded.encode(), hashlib.sha256
    ).hexdigest()
    challenge = _b64encode(hashlib.sha256(verifier.encode()).digest())
    return "https://slack.com/oauth/v2/authorize?" + urlencode(
        {
            "client_id": settings.slack_oauth_client_id,
            "user_scope": _OAUTH_SCOPE,
            "redirect_uri": settings.slack_oauth_redirect_uri,
            "state": f"{encoded}.{signature}",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
    )


def _oauth_verifier(state: str) -> str:
    try:
        encoded, signature = state.split(".", 1)
        expected = hmac.new(
            settings.slack_oauth_client_secret.encode(), encoded.encode(), hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise ValueError("signature")
        payload = json.loads(_b64decode(encoded))
        if payload.get("v") != 1 or int(payload["iat"]) < int(datetime.now(UTC).timestamp()) - 600:
            raise ValueError("expired")
        verifier = _clean_text(payload.get("verifier"))
        if not verifier:
            raise ValueError("verifier")
        return verifier
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise ValueError("invalid Slack OAuth state") from exc


async def exchange_slack_oauth_code(code: str, state: str) -> SlackOAuthExchange:
    """Exchange a verified OAuth code; callers persist only the resulting token encrypted."""
    if not settings.slack_oauth_client_id or not settings.slack_oauth_client_secret:
        raise RuntimeError("Slack OAuth client configuration is missing")
    verifier = _oauth_verifier(state)
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.post(
            "https://slack.com/api/oauth.v2.access",
            data={
                "client_id": settings.slack_oauth_client_id,
                "client_secret": settings.slack_oauth_client_secret,
                "code": code,
                "redirect_uri": settings.slack_oauth_redirect_uri,
                "code_verifier": verifier,
            },
        )
    payload = response.json()
    if response.status_code >= 400 or not payload.get("ok"):
        raise SlackAPIError(_clean_text(payload.get("error")) or "oauth_exchange_failed")
    authed_user = payload.get("authed_user") or {}
    team = payload.get("team") or {}
    token = _clean_text(authed_user.get("access_token"))
    team_id = _clean_text(team.get("id"))
    user_id = _clean_text(authed_user.get("id"))
    if not token or not team_id or not user_id:
        raise SlackAPIError("oauth_exchange_incomplete")
    return SlackOAuthExchange(
        token=token,
        team_id=team_id,
        team_name=_clean_text(team.get("name")),
        user_id=user_id,
    )


def _clean_text(value: object) -> str:
    return _CONTROL_CHARS.sub("", str(value or "")).strip()


def slack_external_id(team_id: str, channel_id: str, root_ts: str) -> str:
    """Return the stable thread identity; Slack timestamps remain opaque text."""
    parts = (_clean_text(team_id), _clean_text(channel_id), _clean_text(root_ts))
    if not all(parts) or any(len(part) > 255 for part in parts):
        raise ValueError("invalid Slack thread identity")
    return f"slack:v1:{parts[0]}:{parts[1]}:{parts[2]}"


def _root_ts(message: dict[str, Any]) -> str:
    return _clean_text(message.get("thread_ts") or message.get("ts"))


def _message_projection(message: dict[str, Any]) -> str:
    """Return a bounded plain-text representation without persisting it."""
    text = _clean_text(message.get("text"))
    if text:
        return text

    blocks = message.get("blocks")
    if not isinstance(blocks, list):
        return "[unsupported Slack block omitted]"

    values: list[str] = []

    def visit(value: object) -> None:
        if isinstance(value, dict):
            maybe_text = value.get("text")
            if isinstance(maybe_text, str):
                values.append(_clean_text(maybe_text))
            for child in value.values():
                if child is not maybe_text:
                    visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    visit(blocks)
    compact = "\n".join(value for value in values if value)
    return compact or "[unsupported Slack block omitted]"


def _thread_version(messages: list[dict[str, Any]]) -> str:
    """Fingerprint all fetched messages without treating timestamps as floats."""
    pieces = []
    for message in messages:
        edited = message.get("edited") or {}
        pieces.append(
            "|".join(
                (
                    _clean_text(message.get("ts")),
                    _clean_text(edited.get("ts") if isinstance(edited, dict) else ""),
                    _clean_text(message.get("subtype")),
                    _clean_text(message.get("deleted_ts")),
                )
            )
        )
    return hashlib.sha256("\n".join(pieces).encode()).hexdigest()


def _thread_hash(messages: list[dict[str, Any]]) -> str:
    """Hash meaningful current thread data; never persist the input projection."""
    pieces = []
    for message in messages:
        pieces.append(
            "\n".join(
                (
                    _clean_text(message.get("ts")),
                    _clean_text(message.get("user") or message.get("bot_id")),
                    _clean_text(message.get("subtype")),
                    _message_projection(message),
                )
            )
        )
    return hashlib.sha256("\n---\n".join(pieces).encode()).hexdigest()


def _message_mentions(message: dict[str, Any], user_id: str) -> bool:
    return user_id in _MENTION_RE.findall(_message_projection(message))


def _is_participating(messages: list[dict[str, Any]], user_id: str, config: dict) -> bool:
    explicit = set(config.get("include_root_timestamps") or [])
    root = _root_ts(messages[0]) if messages else ""
    if root in explicit:
        return True
    return any(
        _clean_text(message.get("user")) == user_id or _message_mentions(message, user_id)
        for message in messages
    )


def _is_automated_noise(messages: list[dict[str, Any]], config: dict) -> bool:
    deny_ids = set(config.get("deny_user_ids") or []) | set(config.get("deny_bot_ids") or [])
    return bool(messages) and all(
        _clean_text(message.get("user") or message.get("bot_id")) in deny_ids
        or _clean_text(message.get("subtype")) in {"bot_message", "channel_join", "channel_leave"}
        for message in messages
    )


def _safe_summary_title(channel_name: str | None, root_ts: str) -> str:
    channel = _clean_text(channel_name) or "Slack"
    return f"#{channel} conversation {root_ts}"


def _summary_markdown(
    summary: SlackSummary, *, title: str, message_count: int, updated_at: str
) -> str:
    return (
        f"# {title}\n\n## Summary\n\n{summary.text.strip()}\n\n"
        f"## Provenance\n\nConversation snapshot: {updated_at}; {message_count} messages.\n"
    )


async def _slack_get(token: str, method: str, params: dict[str, Any]) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer {token}"}
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.get(f"{_SLACK_API}/{method}", params=params, headers=headers)
    if response.status_code == 429:
        retry_after = response.headers.get("Retry-After")
        raise SlackAPIError("rate_limited", retry_after=int(retry_after or 60))
    if response.status_code >= 400:
        raise SlackAPIError(f"http_{response.status_code}")
    payload = response.json()
    if not payload.get("ok"):
        raise SlackAPIError(_clean_text(payload.get("error")) or "slack_api_error")
    return payload


async def _auth_test(token: str) -> dict[str, Any]:
    return await _slack_get(token, "auth.test", {})


async def select_slack_channels(
    stream_id: uuid.UUID,
    channel_ids: list[str],
    mode: StreamMode | None = None,
) -> Stream | None:
    """Validate and activate a Slack stream after local OAuth setup."""
    async with async_session() as session:
        stream = await session.get(Stream, stream_id)
    if stream is None or stream.kind != StreamKind.slack:
        return stream
    token = await resolve_stream_secret(stream, legacy_account="slack")
    if not token:
        raise SlackAPIError("invalid_auth")

    import asyncio

    try:
        async with asyncio.timeout(15):
            names: dict[str, str] = {}
            for channel_id in channel_ids:
                payload = await _slack_get(token, "conversations.info", {"channel": channel_id})
                channel = payload.get("channel") or {}
                if (
                    not isinstance(channel, dict)
                    or channel.get("is_im")
                    or channel.get("is_mpim")
                    or channel.get("is_ext_shared")
                    or not (channel.get("is_channel") or channel.get("is_group"))
                ):
                    raise SlackAPIError("unsupported_channel")
                names[channel_id] = _clean_text(channel.get("name"))
    except (TimeoutError, httpx.HTTPError):
        raise SlackAPIError("connection_unavailable") from None

    async with async_session() as session:
        stream = await session.get(Stream, stream_id)
        if stream is None:
            return None
        stream.config = {
            **(stream.config or {}),
            "channel_ids": channel_ids,
            "channel_names": names,
        }
        stream.mode = mode or StreamMode.capture
        stream.poll_interval_seconds = max(
            stream.poll_interval_seconds, settings.slack_snapshot_interval_seconds
        )
        stream.enabled = True
        stream.last_error = None
        from lucid.streams.queue import enqueue_stream_poll

        await session.flush()
        await enqueue_stream_poll(stream, session=session)
        await session.commit()
        await session.refresh(stream)
        return stream


async def _fetch_thread(token: str, channel_id: str, root_ts: str) -> list[dict[str, Any]]:
    """Fetch a complete bounded thread or raise when the cap is exceeded."""
    cursor: str | None = None
    messages: list[dict[str, Any]] = []
    while True:
        params: dict[str, Any] = {
            "channel": channel_id,
            "ts": root_ts,
            "limit": settings.slack_max_messages_per_thread,
        }
        if cursor:
            params["cursor"] = cursor
        payload = await _slack_get(token, "conversations.replies", params)
        page = [message for message in payload.get("messages", []) if isinstance(message, dict)]
        messages.extend(page)
        if len(messages) > settings.slack_max_messages_per_thread:
            raise SlackAPIError("thread_over_limit")
        cursor = _clean_text((payload.get("response_metadata") or {}).get("next_cursor")) or None
        if not cursor:
            return messages


@routed(
    "slack_summary",
    evidence=lambda messages: "\n\n".join(_message_projection(m) for m in messages),
)
async def _summarize(messages: list[dict[str, Any]]) -> SlackSummary | None:
    """Return a constrained model summary, never a raw-message fallback."""
    temporary = "\n\n".join(_message_projection(message) for message in messages)
    if not temporary.strip() or len(temporary) > settings.slack_temporary_thread_chars:
        return None

    from openai import AsyncOpenAI  # noqa: PLC0415

    provider = current_provider()
    client = AsyncOpenAI(
        base_url=provider.base_url,
        api_key=provider.api_key,
        timeout=30.0,
        max_retries=0,
        http_client=own_http_client(httpx.AsyncClient(trust_env=False, follow_redirects=False)),
    )
    try:
        response = await client.chat.completions.create(
            model=provider.model,
            messages=[
                {"role": "system", "content": _SUMMARY_PROMPT},
                {"role": "user", "content": temporary},
            ],
            **generation_parameters(provider, 0.0, 700),
        )
        raw = (response.choices[0].message.content or "").strip()
        if raw.startswith("```"):
            raw = raw.split("\n", 1)[-1].removesuffix("```").strip()
        payload = json.loads(raw)
        summary = _clean_text(payload.get("summary"))
        labels = [
            value
            for value in payload.get("labels", [])
            if value
            in {
                "decision",
                "needs_reply",
                "urgent",
                "reference",
                "informational",
                "promotional_or_noise",
            }
        ]
        if not summary or len(summary) > settings.slack_summary_max_chars:
            return None
        return SlackSummary(text=summary, labels=list(dict.fromkeys(labels)))
    except Exception:
        # Provider exceptions can echo request content. Keep raw Slack text out
        # of logs as well as storage, even when summary generation fails.
        log.warning("Slack summary generation failed")
        return None


def _summary_disposition(summary: SlackSummary) -> tuple[TriageDisposition, str]:
    if "promotional_or_noise" in summary.labels:
        return TriageDisposition.quarantined, "slack_summary:uncertain_noise"
    return TriageDisposition.indexed, "slack_summary:admitted"


async def _record_pending(stream: Stream, candidate: SlackCandidate) -> None:
    """Persist a body-free candidate before its Slack history page advances."""
    ref = {
        "provider": "slack",
        "team_id": candidate.team_id,
        "channel_id": candidate.channel_id,
        "root_ts": candidate.root_ts,
        "reply_count": candidate.reply_count,
        "history_hint": candidate.source_version_hint,
        "discovered_at": datetime.now(UTC).isoformat(),
    }
    async with async_session() as session:
        row = (
            await session.execute(
                select(StreamTriageLedger).where(
                    StreamTriageLedger.stream_id == stream.id,
                    StreamTriageLedger.external_id == candidate.external_id,
                )
            )
        ).scalar_one_or_none()
        if row is None:
            session.add(
                StreamTriageLedger(
                    stream_id=stream.id,
                    external_id=candidate.external_id,
                    disposition=TriageDisposition.pending,
                    decided_by_rule="slack_snapshot_pending",
                    policy_version="slack-v1",
                    message_ref=ref,
                    source_version=candidate.source_version_hint,
                )
            )
        elif row.disposition == TriageDisposition.pending:
            row.message_ref = ref
        elif row.disposition in {TriageDisposition.indexed, TriageDisposition.quarantined}:
            previous_hint = _clean_text((row.message_ref or {}).get("history_hint"))
            if previous_hint != candidate.source_version_hint:
                # Retain document_id for a hash-gated update/rebuild, but
                # requeue this root because history now reports a new revision.
                row.disposition = TriageDisposition.pending
                row.decided_by_rule = "slack_snapshot_pending"
                row.message_ref = ref
        await session.commit()


async def _claim_pending(stream_id: uuid.UUID) -> list[StreamTriageLedger]:
    """Return the oldest bounded Slack candidates; stream polling holds the lock."""
    async with async_session() as session:
        rows = await session.execute(
            select(StreamTriageLedger)
            .where(
                StreamTriageLedger.stream_id == stream_id,
                StreamTriageLedger.disposition == TriageDisposition.pending,
                StreamTriageLedger.decided_by_rule == "slack_snapshot_pending",
            )
            .order_by(StreamTriageLedger.decided_at, StreamTriageLedger.id)
            .limit(settings.slack_snapshot_batch_size)
        )
        return list(rows.scalars())


async def _enqueue_reconciliation(stream: Stream) -> None:
    """Round-robin recent indexed summaries through bounded change detection."""
    cursor = dict(stream.cursor or {})
    after_id = int(cursor.get("reconcile_after_ledger_id") or 0)

    async with async_session() as session:
        # Drain durable discovery work before placing old indexed roots back on
        # the same FIFO queue. Otherwise periodic reconciliation could starve
        # an overflow discovered by conversations.history.
        pending = await session.scalar(
            select(StreamTriageLedger.id)
            .where(
                StreamTriageLedger.stream_id == stream.id,
                StreamTriageLedger.disposition == TriageDisposition.pending,
                StreamTriageLedger.decided_by_rule == "slack_snapshot_pending",
            )
            .limit(1)
        )
        if pending is not None:
            return
        base_stmt = (
            select(StreamTriageLedger)
            .where(
                StreamTriageLedger.stream_id == stream.id,
                StreamTriageLedger.disposition == TriageDisposition.indexed,
            )
            .order_by(StreamTriageLedger.id)
            .limit(settings.slack_reconciliation_roots_per_poll)
        )
        stmt = base_stmt.where(StreamTriageLedger.id > after_id)
        rows = list((await session.execute(stmt)).scalars())
        if not rows and after_id:
            rows = list((await session.execute(base_stmt)).scalars())
        for row in rows:
            row.disposition = TriageDisposition.pending
            row.decided_by_rule = "slack_snapshot_pending"
        await session.commit()

    if rows:
        cursor["reconcile_after_ledger_id"] = rows[-1].id
        await update_stream_cursor(stream.id, cursor)


async def _purge_document(document_id: uuid.UUID | None) -> None:
    if document_id is None:
        return
    async with async_session() as session:
        await session.execute(delete(Document).where(Document.id == document_id))
        await session.commit()


async def _reject_pending(
    stream: Stream,
    row: StreamTriageLedger,
    *,
    reason: str,
    source_version: str | None = None,
) -> None:
    purge_required = reason in {"slack_deleted", "slack_thread_over_limit"}
    await _purge_document(row.document_id if purge_required else None)
    async with async_session() as session:
        current = await session.get(StreamTriageLedger, row.id)
        if current is None:
            return
        if reason in {"slack_deleted", "slack_thread_over_limit"}:
            current.document_id = None
        current.disposition = TriageDisposition.rejected
        current.decided_by_rule = reason
        current.message_ref = {
            key: value
            for key, value in (current.message_ref or {}).items()
            if key
            in {
                "provider",
                "team_id",
                "channel_id",
                "root_ts",
                "reply_count",
                "history_hint",
                "discovered_at",
            }
        }
        if source_version:
            current.source_version = source_version
        await session.commit()
        observe("rejected")


def _candidate_from_history(
    team_id: str, channel_id: str, message: dict[str, Any]
) -> SlackCandidate | None:
    root_ts = _root_ts(message)
    if not root_ts:
        return None
    try:
        external_id = slack_external_id(team_id, channel_id, root_ts)
    except ValueError:
        return None
    reply_count = int(message.get("reply_count") or 0)
    hint = hashlib.sha256(
        f"{root_ts}|{reply_count}|{_clean_text((message.get('edited') or {}).get('ts'))}".encode()
    ).hexdigest()
    return SlackCandidate(external_id, team_id, channel_id, root_ts, reply_count, hint)


async def _discover_candidates(stream: Stream, token: str, team_id: str) -> dict:
    """Discover roots and persist all page identities before saving each cursor."""
    cursor_state = dict(stream.cursor or {})
    channels_state = dict(cursor_state.get("channels") or {})
    config = stream.config or {}
    selected = list(config.get("channel_ids") or [])

    for channel_id in selected:
        state = dict(channels_state.get(channel_id) or {})
        page_cursor = _clean_text(state.get("history_cursor")) or None
        initial_backfill = not bool(state.get("backfill_complete"))
        for _ in range(settings.slack_history_pages_per_poll):
            # A Slack pagination cursor walks a point-in-time result set. Keep
            # it only while draining that set; once complete, query from the
            # committed high-water timestamp with an inclusive overlap.
            params: dict[str, Any] = {"channel": channel_id, "limit": 100}
            if page_cursor:
                params["cursor"] = page_cursor
            elif not initial_backfill and _clean_text(state.get("high_water_ts")):
                params["oldest"] = _clean_text(state["high_water_ts"])
                params["inclusive"] = True
            elif initial_backfill:
                params["limit"] = min(100, settings.slack_initial_backfill_roots)
            payload = await _slack_get(token, "conversations.history", params)
            messages = [
                message for message in payload.get("messages", []) if isinstance(message, dict)
            ]
            if not _clean_text(state.get("cycle_high_water_ts")) and messages:
                # history is newest-first; max is defensive against fixtures
                # and timestamp ties. This becomes durable only after every
                # page in the catch-up set has been recorded.
                state["cycle_high_water_ts"] = max(
                    (_clean_text(message.get("ts")) for message in messages),
                    key=lambda value: float(value),
                )
            for message in reversed(messages):  # oldest discovery first within a page
                candidate = _candidate_from_history(team_id, channel_id, message)
                if candidate is not None:
                    await _record_pending(stream, candidate)
            next_cursor = _clean_text((payload.get("response_metadata") or {}).get("next_cursor"))
            if initial_backfill:
                # v1 deliberately begins with one bounded page, rather than
                # silently enrolling a channel's full history. The page's
                # identities are already durable at this point.
                state["backfill_complete"] = True
                state["history_cursor"] = None
                if state.get("cycle_high_water_ts"):
                    state["high_water_ts"] = state.pop("cycle_high_water_ts")
            elif next_cursor:
                state["history_cursor"] = next_cursor
            else:
                state["history_cursor"] = None
                if state.get("cycle_high_water_ts"):
                    state["high_water_ts"] = state.pop("cycle_high_water_ts")
            channels_state[channel_id] = state
            cursor_state["channels"] = channels_state
            cursor_state["schema_version"] = 1
            await update_stream_cursor(stream.id, cursor_state)
            stream.cursor = cursor_state
            page_cursor = next_cursor or None
            if initial_backfill or not page_cursor:
                break
    return cursor_state


async def _process_pending(stream: Stream, token: str, user_id: str) -> None:
    config = stream.config or {}
    for row in await _claim_pending(stream.id):
        observe("discovered")
        ref = row.message_ref or {}
        channel_id = _clean_text(ref.get("channel_id"))
        root_ts = _clean_text(ref.get("root_ts"))
        reply_count = int(ref.get("reply_count") or 0)
        if not channel_id or not root_ts:
            await _reject_pending(stream, row, reason="slack_invalid_identity")
            continue
        if reply_count + 1 > settings.slack_max_messages_per_thread:
            await _reject_pending(stream, row, reason="slack_thread_over_limit")
            continue
        try:
            messages = await _fetch_thread(token, channel_id, root_ts)
        except SlackAPIError as exc:
            if exc.code == "thread_over_limit":
                await _reject_pending(stream, row, reason="slack_thread_over_limit")
                continue
            raise
        if not messages:
            await _reject_pending(stream, row, reason="slack_deleted")
            continue
        version = _thread_version(messages)
        content_hash = _thread_hash(messages)
        if not _is_participating(messages, user_id, config):
            await _reject_pending(
                stream, row, reason="slack_not_participating", source_version=version
            )
            continue
        if _is_automated_noise(messages, config):
            await _reject_pending(
                stream, row, reason="slack_automated_noise", source_version=version
            )
            continue
        summary = await _summarize(messages)
        if summary is None:
            observe("item_errors")
            await _reject_pending(
                stream, row, reason="slack_summary_unavailable", source_version=version
            )
            continue

        channel_names = config.get("channel_names") or {}
        title = _safe_summary_title(channel_names.get(channel_id), root_ts)
        updated_at = _clean_text(messages[-1].get("ts"))
        meta = {
            "slack": {
                "schema_version": 1,
                "team_id": _clean_text(ref.get("team_id")),
                "channel_id": channel_id,
                "channel_name": _clean_text(channel_names.get(channel_id)),
                "root_ts": root_ts,
                "message_count": len(messages),
                "updated_at": updated_at,
                "participation_reason": "participation_or_mention",
                "thread_state": "active",
            }
        }
        disposition, rule = _summary_disposition(summary)
        summary_ref = {**ref, "title": title, "summary": summary.text, "labels": summary.labels}
        if disposition == TriageDisposition.quarantined:
            observe("quarantined")
            await write_ledger_entry(
                stream_id=stream.id,
                external_id=row.external_id,
                disposition=disposition,
                decided_by_rule=rule,
                policy_version="slack-v1",
                labels=summary.labels,
                message_ref=summary_ref,
                source_version=version,
                content_hash=content_hash,
            )
            continue

        parts = tuple(
            TextPart(
                id=f"message:{message['ts']}",
                text=message.get("text") or "",
                pointer=f"/messages/{index}/text",
                author=message.get("user"),
                timestamp=message["ts"],
            )
            for index, message in enumerate(messages)
        )
        acquired = AcquiredContent(
            raw_bytes="\n\n".join(
                f"[{part.timestamp}] {part.author or ''}\n{part.text}" for part in parts
            ).encode(),
            content_type="text/markdown",
            title=title,
            meta=meta,
            structured=meta["slack"].copy(),
            text_parts=parts,
            coverage={"messages": "acquired_bounded_thread", "attachments": "not_fetched"},
        )
        if row.content_hash == content_hash and row.document_id is not None:
            await update_document_source_meta(row.document_id, meta, acquired=acquired)
            await write_ledger_entry(
                stream_id=stream.id,
                external_id=row.external_id,
                disposition=TriageDisposition.indexed,
                decided_by_rule="slack_meta_update",
                policy_version="slack-v1",
                labels=summary.labels,
                message_ref=summary_ref,
                source_version=version,
                content_hash=content_hash,
                document_id=row.document_id,
            )
            continue

        document_id = await upsert_stream_item(acquired, "slack", stream.id, row.external_id)
        await write_ledger_entry(
            stream_id=stream.id,
            external_id=row.external_id,
            disposition=TriageDisposition.indexed,
            decided_by_rule=rule,
            policy_version="slack-v1",
            labels=summary.labels,
            message_ref=summary_ref,
            source_version=version,
            content_hash=content_hash,
            document_id=document_id,
        )


@sync
async def poll_slack_stream(stream: Stream) -> None:
    """Capture one bounded set of permitted Slack threads for a configured stream."""
    from lucid.streams.service import stream_poll_lock

    async with stream_poll_lock(stream.id) as acquired:
        if not acquired:
            outcome(skipped=True, message_key="duplicate")
            return
        await _poll_slack_stream(stream)


async def _poll_slack_stream(stream: Stream) -> None:
    cursor = stream.cursor or {}
    not_before = _clean_text(cursor.get("not_before"))
    if not_before:
        try:
            if datetime.fromisoformat(not_before) > datetime.now(UTC):
                outcome(skipped=True, message_key="rate_limited")
                return
        except ValueError:
            pass

    token = await resolve_stream_secret(stream, legacy_account="slack")
    if not token:
        await disable_stream_immediately(stream.id, "No stored Slack token found")
        return
    config = stream.config or {}
    if not config.get("channel_ids"):
        await record_stream_failure(stream.id, "No Slack channels configured", threshold=5)
        return
    try:
        auth = await _auth_test(token)
        team_id = _clean_text(auth.get("team_id"))
        user_id = _clean_text(auth.get("user_id"))
        if not team_id or not user_id or team_id != _clean_text(config.get("team_id")):
            await disable_stream_immediately(stream.id, "Slack workspace authentication mismatch")
            return
        stream.cursor = await _discover_candidates(stream, token, team_id)
        await _enqueue_reconciliation(stream)
        await _process_pending(stream, token, user_id)
        await record_stream_success(stream.id)
    except SlackAPIError as exc:
        if exc.code in {"invalid_auth", "token_revoked", "missing_scope", "account_inactive"}:
            await disable_stream_immediately(stream.id, f"Slack authorization failed: {exc.code}")
        elif exc.code == "rate_limited":
            outcome(skipped=True, message_key="rate_limited")
            retry_after = exc.retry_after or 60
            updated = dict(stream.cursor or {})
            updated["not_before"] = (
                datetime.now(UTC) + timedelta(seconds=retry_after)
            ).isoformat()
            await update_stream_cursor(stream.id, updated)
            await record_stream_success(stream.id)
        else:
            await record_stream_failure(stream.id, f"Slack API error: {exc.code}", threshold=5)
    except Exception as exc:
        log.exception("Slack stream %s: poll failed", stream.id)
        await record_stream_failure(stream.id, str(exc), threshold=5)

"""Stream endpoints — list, create, update, delete, and force-poll subscriptions."""

from fastapi import APIRouter
from sqlalchemy.exc import IntegrityError

from hermione.api.errors import APIError
from hermione.api.routers._common import parse_stream_kind, parse_uuid
from hermione.api.schemas import (
    EmailStreamCreateRequest,
    GithubStreamCreateRequest,
    JiraStreamCreateRequest,
    StreamCreateRequest,
    StreamModel,
    StreamUpdateRequest,
)
from hermione.ingest.streams.rss import resolve_feed_title
from hermione.models.knowledge import Stream, StreamKind, StreamMode
from hermione.streams.service import (
    create_stream,
    delete_stream,
    get_streams,
    poll_rss_stream,
    reset_stream_cursor,
    update_stream,
)

router = APIRouter()
_SUPPORTED_STREAM_KINDS = {StreamKind.rss}

# Credential keys are CLI-only and must never arrive over HTTP.
_FORBIDDEN_CONFIG_KEYS = {"password", "secret", "secret_ref"}


def _unsupported_stream_error(kind: StreamKind | str) -> APIError:
    value = kind.value if isinstance(kind, StreamKind) else kind
    return APIError(
        "unsupported_stream_kind",
        (
            f"{value} streams are unavailable in split deployments until Hermione has "
            "a shared backend secret store. RSS is the only supported stream kind today."
        ),
        400,
    )


def _to_model(stream: Stream) -> StreamModel:
    """Build the API response model from a Stream row, serializing kind/mode enums."""
    safe_config = None
    if stream.config:
        safe_config = {k: v for k, v in stream.config.items() if k not in _FORBIDDEN_CONFIG_KEYS}
    return StreamModel(
        id=stream.id,
        kind=stream.kind.value,
        mode=stream.mode.value,
        url=stream.url,
        title=stream.title,
        enabled=stream.enabled,
        poll_interval_seconds=stream.poll_interval_seconds,
        last_polled_at=stream.last_polled_at,
        last_success_at=stream.last_success_at,
        consecutive_failures=stream.consecutive_failures,
        last_error=stream.last_error,
        created_at=stream.created_at,
        config=safe_config,
    )


@router.get("/streams", response_model=list[StreamModel])
async def list_streams() -> list[StreamModel]:
    """List all stream subscriptions with their status fields."""
    streams = await get_streams(kind=StreamKind.rss)
    return [_to_model(s) for s in streams]


@router.post("/streams", response_model=StreamModel)
async def create(body: StreamCreateRequest) -> StreamModel:
    """Create a stream subscription. Passwords/credentials are never accepted here."""
    kind = parse_stream_kind(body.kind)
    if kind not in _SUPPORTED_STREAM_KINDS:
        raise _unsupported_stream_error(kind)
    config = body.config or {}
    leaked = _FORBIDDEN_CONFIG_KEYS & set(config)
    if leaked:
        raise APIError(
            "credentials_not_allowed",
            "email credentials are CLI-only; do not send them over the API"
            f" (offending keys: {', '.join(sorted(leaked))})",
            400,
        )
    try:
        mode = StreamMode(body.mode) if body.mode else None
    except ValueError:
        raise APIError(
            "invalid_mode", f"unknown mode {body.mode!r}; valid: inbox, capture", 400
        ) from None
    title = body.title
    if kind == StreamKind.rss and not title:
        title = await resolve_feed_title(body.url, fallback=body.url)
    try:
        stream = await create_stream(
            kind=kind,
            url=body.url,
            title=title,
            config=body.config,
            poll_interval_seconds=body.poll_interval_seconds,
            mode=mode,
        )
    except IntegrityError:
        raise APIError(
            "stream_exists",
            f"a {body.kind} stream for {body.url} already exists",
            409,
        ) from None
    return _to_model(stream)


@router.post("/streams/email", response_model=StreamModel)
async def create_email(body: EmailStreamCreateRequest) -> StreamModel:
    """Email connectors are disabled in split deployments."""
    raise _unsupported_stream_error(StreamKind.email)


@router.post("/streams/github", response_model=StreamModel)
async def create_github(body: GithubStreamCreateRequest) -> StreamModel:
    """GitHub connectors are disabled in split deployments."""
    raise _unsupported_stream_error(StreamKind.github)


@router.post("/streams/jira", response_model=StreamModel)
async def create_jira(body: JiraStreamCreateRequest) -> StreamModel:
    """Jira connectors are disabled in split deployments."""
    raise _unsupported_stream_error(StreamKind.jira)


@router.patch("/streams/{stream_id}", response_model=StreamModel)
async def update(stream_id: str, body: StreamUpdateRequest) -> StreamModel:
    """Enable/disable a stream, change its poll interval, or change its mode."""
    try:
        mode = StreamMode(body.mode) if body.mode else None
    except ValueError:
        raise APIError(
            "invalid_mode", f"unknown mode {body.mode!r}; valid: inbox, capture", 400
        ) from None
    stream = await update_stream(
        parse_uuid(stream_id),
        enabled=body.enabled,
        poll_interval_seconds=body.poll_interval_seconds,
        mode=mode,
    )
    if stream is None:
        raise APIError("not_found", f"stream {stream_id} not found", 404)
    if stream.kind not in _SUPPORTED_STREAM_KINDS:
        raise _unsupported_stream_error(stream.kind)
    return _to_model(stream)


@router.delete("/streams/{stream_id}")
async def delete(stream_id: str) -> dict:
    """Unsubscribe from a stream. Existing documents are retained but unlinked."""
    sid = parse_uuid(stream_id)
    streams = await get_streams(kind=StreamKind.rss)
    if not any(s.id == sid for s in streams):
        raise APIError("not_found", f"stream {stream_id} not found", 404)
    await delete_stream(sid)
    return {"deleted": True}


@router.post("/streams/{stream_id}/poll", response_model=StreamModel)
async def poll(stream_id: str) -> StreamModel:
    """Force a poll of the stream now and return the updated stream record."""
    sid = parse_uuid(stream_id)
    streams = await get_streams(kind=StreamKind.rss)
    stream = next((s for s in streams if s.id == sid), None)
    if stream is None:
        raise APIError("not_found", f"stream {stream_id} not found", 404)
    await poll_rss_stream(stream)
    # Re-fetch after poll so last_polled_at and other timestamps are current.
    streams = await get_streams(kind=StreamKind.rss)
    updated = next((s for s in streams if s.id == sid), stream)
    return _to_model(updated)


@router.post("/streams/{stream_id}/reset-cursor")
async def reset_cursor(stream_id: str) -> dict:
    """Clear the stored stream cursor so the next poll re-fetches from the source."""
    sid = parse_uuid(stream_id)
    streams = await get_streams(kind=StreamKind.rss)
    if not any(s.id == sid for s in streams):
        raise APIError("not_found", f"stream {stream_id} not found", 404)
    await reset_stream_cursor(sid)
    return {"cursor_reset": True}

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
    poll_email_stream,
    poll_rss_stream,
    update_stream,
)

router = APIRouter()

# Credential keys are CLI-only and must never arrive over HTTP.
_FORBIDDEN_CONFIG_KEYS = {"password", "secret", "secret_ref"}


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
    streams = await get_streams()
    return [_to_model(s) for s in streams]


@router.post("/streams", response_model=StreamModel)
async def create(body: StreamCreateRequest) -> StreamModel:
    """Create a stream subscription. Passwords/credentials are never accepted here."""
    kind = parse_stream_kind(body.kind)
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
    """Create an IMAP email stream. Password is written to the OS keyring, never the database."""
    import keyring

    from hermione.ingest.streams.imap import _assert_public_host

    try:
        _assert_public_host(body.host)
    except ValueError as exc:
        raise APIError("invalid_host", str(exc), 400) from None

    try:
        mode = StreamMode(body.mode) if body.mode else None
    except ValueError:
        raise APIError(
            "invalid_mode",
            f"unknown mode {body.mode!r}; valid: inbox, capture",
            400,
        ) from None

    secret_ref = f"hermione:imap:{body.host}"
    keyring.set_password(secret_ref, body.username, body.password)

    mailbox_list = [m.strip() for m in body.mailboxes.split(",") if m.strip()]
    config = {
        "host": body.host,
        "port": body.port,
        "username": body.username,
        "secret_ref": secret_ref,
        "mailboxes": mailbox_list,
    }

    try:
        stream = await create_stream(
            kind=StreamKind.email,
            url=f"imap://{body.host}",
            title=f"{body.username} ({body.host})",
            config=config,
            mode=mode,
        )
    except IntegrityError:
        raise APIError(
            "stream_exists",
            f"an email stream for {body.username} on {body.host} already exists",
            409,
        ) from None

    return _to_model(stream)


@router.post("/streams/github", response_model=StreamModel)
async def create_github(body: GithubStreamCreateRequest) -> StreamModel:
    """Create a GitHub stream. Token is written to the OS keyring, never the database."""
    import keyring

    parts = body.owner_repo.strip("/").split("/", 1)
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise APIError("invalid_repo", "owner_repo must be in 'owner/repo' format", 400)

    owner_repo = f"{parts[0]}/{parts[1]}"

    try:
        mode = StreamMode(body.mode) if body.mode else None
    except ValueError:
        raise APIError(
            "invalid_mode",
            f"unknown mode {body.mode!r}; valid: inbox, capture",
            400,
        ) from None

    secret_ref = f"hermione:github:{owner_repo.replace('/', ':')}"
    keyring.set_password(secret_ref, "token", body.token)

    config = {"repos": [owner_repo], "secret_ref": secret_ref}

    try:
        stream = await create_stream(
            kind=StreamKind.github,
            url=f"https://github.com/{owner_repo}",
            title=owner_repo,
            config=config,
            mode=mode,
        )
    except IntegrityError:
        raise APIError(
            "stream_exists",
            f"a GitHub stream for {owner_repo} already exists",
            409,
        ) from None

    return _to_model(stream)


@router.post("/streams/jira", response_model=StreamModel)
async def create_jira(body: JiraStreamCreateRequest) -> StreamModel:
    """Create a Jira stream. API token is written to the OS keyring, never the database."""
    from urllib.parse import urlparse

    import keyring

    try:
        site_host = urlparse(body.site_url).hostname or body.site_url
    except Exception:
        site_host = body.site_url

    try:
        mode = StreamMode(body.mode) if body.mode else None
    except ValueError:
        raise APIError(
            "invalid_mode",
            f"unknown mode {body.mode!r}; valid: inbox, capture",
            400,
        ) from None

    secret_ref = f"hermione:jira:{site_host}"
    keyring.set_password(secret_ref, "token", body.token)

    config: dict = {
        "site_url": body.site_url,
        "email": body.email,
        "project": body.project,
        "secret_ref": secret_ref,
    }
    if body.jql:
        config["jql"] = body.jql

    try:
        stream = await create_stream(
            kind=StreamKind.jira,
            url=f"{body.site_url.rstrip('/')}/{body.project}",
            title=f"{body.project} ({site_host})",
            config=config,
            mode=mode,
        )
    except IntegrityError:
        raise APIError(
            "stream_exists",
            f"a Jira stream for {body.project} on {body.site_url} already exists",
            409,
        ) from None

    return _to_model(stream)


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
    return _to_model(stream)


@router.delete("/streams/{stream_id}")
async def delete(stream_id: str) -> dict:
    """Unsubscribe from a stream. Existing documents are retained but unlinked."""
    sid = parse_uuid(stream_id)
    streams = await get_streams()
    if not any(s.id == sid for s in streams):
        raise APIError("not_found", f"stream {stream_id} not found", 404)
    await delete_stream(sid)
    return {"deleted": True}


@router.post("/streams/{stream_id}/poll", response_model=StreamModel)
async def poll(stream_id: str) -> StreamModel:
    """Force a poll of the stream now and return the updated stream record."""
    sid = parse_uuid(stream_id)
    streams = await get_streams()
    stream = next((s for s in streams if s.id == sid), None)
    if stream is None:
        raise APIError("not_found", f"stream {stream_id} not found", 404)
    if stream.kind == StreamKind.email:
        await poll_email_stream(stream)
    elif stream.kind == StreamKind.rss:
        await poll_rss_stream(stream)
    elif stream.kind == StreamKind.github:
        from hermione.ingest.streams.github import poll_github_stream

        await poll_github_stream(stream)
    elif stream.kind == StreamKind.jira:
        from hermione.ingest.streams.jira import poll_jira_stream

        await poll_jira_stream(stream)
    else:
        raise APIError(
            "poll_unsupported", f"polling is not supported for {stream.kind.value} streams", 400
        )
    # Re-fetch after poll so last_polled_at and other timestamps are current.
    streams = await get_streams()
    updated = next((s for s in streams if s.id == sid), stream)
    return _to_model(updated)

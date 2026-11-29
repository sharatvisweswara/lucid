"""Stream endpoints — list, create, update, delete, and force-poll subscriptions."""

from contextlib import asynccontextmanager

from fastapi import APIRouter
from sqlalchemy.exc import IntegrityError

from lucid.api.errors import APIError
from lucid.api.routers._common import parse_stream_kind, parse_uuid
from lucid.api.schemas import (
    EmailCaptureStatusModel,
    EmailCaptureUpdateRequest,
    EmailStreamCreateRequest,
    GithubStreamCreateRequest,
    JiraStreamCreateRequest,
    PrivacyStreamCreateRequest,
    SlackChannelSelectionRequest,
    SlackOAuthStartResponse,
    StreamCreateRequest,
    StreamModel,
    StreamUpdateRequest,
)
from lucid.ingest.streams.email_capture import (
    parse_email_capture_config,
    validate_watched_mailboxes,
)
from lucid.models.knowledge import Stream, StreamKind, StreamMode
from lucid.streams.plaid_scope import selected_scope
from lucid.streams.queue import (
    SyncQueueError,
    can_sync,
    enqueue_stream_poll,
    scoped_poll_queue,
    sync_statuses,
)
from lucid.streams.service import (
    create_stream,
    delete_stream,
    get_email_capture_statuses,
    get_streams,
    poll_rss_stream,
    reset_stream_cursor,
    stream_poll_lock,
    update_email_capture_config,
    update_stream,
)
from lucid.streams.setup import SourceValidationError, connect_source

router = APIRouter()

# Credential keys are CLI-only and must never arrive over HTTP.
_FORBIDDEN_CONFIG_KEYS = {"password", "secret", "secret_ref", "secret_id", "ciphertext"}


def _unsupported_stream_error(kind: StreamKind | str) -> APIError:
    value = kind.value if isinstance(kind, StreamKind) else kind
    return APIError(
        "unsupported_stream_kind",
        f"{value} streams are not supported by this endpoint.",
        400,
    )


def _parse_mode(value: str | None) -> StreamMode | None:
    try:
        return StreamMode(value) if value else None
    except ValueError:
        raise APIError(
            "invalid_mode", f"unknown mode {value!r}; valid: inbox, capture", 400
        ) from None


def _safe_config(config: dict | None) -> dict | None:
    """Filter secret-shaped config keys recursively before serializing a stream."""
    if config is None:
        return None

    def filter_value(value):
        if isinstance(value, dict):
            return {
                key: filter_value(item)
                for key, item in value.items()
                if key.casefold() not in _FORBIDDEN_CONFIG_KEYS
                and not any(
                    token in key.casefold() for token in ("password", "secret", "ciphertext")
                )
            }
        if isinstance(value, list):
            return [filter_value(item) for item in value]
        return value

    return filter_value(config)


def _to_model(stream: Stream, capture_status=None, sync_status=None) -> StreamModel:
    """Build the API response model from a Stream row, serializing kind/mode enums."""
    is_plaid = stream.kind == StreamKind.plaid
    if is_plaid:
        from lucid.streams.plaid_display import selected_accounts

        # Existing reconnect UI needs authorized account IDs, and billing reads
        # the environment. Provider Item, profile and display caches stay private.
        safe_config = {
            key: stream.config[key]
            for key in ("environment", "account_ids")
            if key in (stream.config or {})
        }
    else:
        safe_config = _safe_config(stream.config)
    capture = None
    if stream.kind == StreamKind.email:
        from lucid.ingest.streams.email_capture import parse_email_capture_config

        policy = parse_email_capture_config(stream.config)
        status = capture_status
        capture = EmailCaptureStatusModel(
            strategy=policy.strategy,
            label=(
                "Starred / Flagged" if policy.strategy.value == "starred" else "Capture all mail"
            ),
            skipped_count=status.skipped_count if status else 0,
            pending_count=status.pending_count if status else 0,
            oldest_skipped_checked_at=status.oldest_skipped_checked_at if status else None,
            most_recent_signal_matched_at=status.most_recent_signal_matched_at if status else None,
        )
    return StreamModel(
        id=stream.id,
        kind=stream.kind.value,
        mode=stream.mode.value,
        url=f"plaid:{stream.id}" if is_plaid else stream.url,
        title=stream.title,
        enabled=stream.enabled,
        poll_interval_seconds=stream.poll_interval_seconds,
        last_polled_at=stream.last_polled_at,
        last_success_at=stream.last_success_at,
        consecutive_failures=stream.consecutive_failures,
        last_error=stream.last_error,
        created_at=stream.created_at,
        config=safe_config,
        capture_status=capture,
        sync_status=sync_status,
        retry_at=stream.plaid_next_poll_at if is_plaid and stream.enabled else None,
        sync_coverage=(stream.cursor or {}).get("coverage"),
        selected_accounts=selected_accounts(stream) if is_plaid else None,
    )


@router.get("/streams", response_model=list[StreamModel])
async def list_streams() -> list[StreamModel]:
    """List all stream subscriptions with their status fields."""
    streams = await get_streams()
    statuses = await get_email_capture_statuses(
        [s.id for s in streams if s.kind == StreamKind.email]
    )
    sync = await sync_statuses(streams)
    return [_to_model(s, statuses.get(s.id), sync.get(s.id)) for s in streams]


@router.post("/streams", response_model=StreamModel)
async def create(body: StreamCreateRequest) -> StreamModel:
    """Create a stream subscription. Passwords/credentials are never accepted here."""
    kind = parse_stream_kind(body.kind)
    if kind != StreamKind.rss:
        raise _unsupported_stream_error(kind)
    config = body.config or {}
    leaked = _FORBIDDEN_CONFIG_KEYS & set(config)
    if leaked:
        raise APIError(
            "credentials_not_allowed",
            "do not send credentials through the generic stream endpoint"
            f" (offending keys: {', '.join(sorted(leaked))})",
            400,
        )
    mode = _parse_mode(body.mode)
    title = body.title
    try:
        stream = await connect_source(
            kind=kind,
            url=body.url,
            title=title,
            config=body.config,
            poll_interval_seconds=body.poll_interval_seconds,
            mode=mode,
        )
    except SourceValidationError as exc:
        raise APIError("source_validation_failed", str(exc), 400) from None
    except SyncQueueError as exc:
        raise APIError("sync_queue_unavailable", str(exc), 503) from None
    except IntegrityError:
        raise APIError(
            "stream_exists",
            f"a {body.kind} stream for {body.url} already exists",
            409,
        ) from None
    return _to_model(stream, sync_status="queued")


@router.post("/streams/email", response_model=StreamModel)
async def create_email(body: EmailStreamCreateRequest) -> StreamModel:
    """Create an email stream and store its password encrypted in the database."""
    mailboxes = [m.strip() for m in body.mailboxes.split(",") if m.strip()] or ["INBOX"]
    mailboxes = validate_watched_mailboxes(mailboxes)
    capture_config = body.email_capture or parse_email_capture_config(None)
    try:
        stream = await connect_source(
            kind=StreamKind.email,
            url=f"imap://{body.host}",
            title=body.username,
            config={
                "host": body.host,
                "port": body.port,
                "username": body.username,
                "mailboxes": mailboxes,
                "email_capture": capture_config.model_dump(mode="json"),
            },
            mode=_parse_mode(body.mode),
            secret_value=body.password,
        )
    except SourceValidationError as exc:
        raise APIError("source_validation_failed", str(exc), 400) from None
    except SyncQueueError as exc:
        raise APIError("sync_queue_unavailable", str(exc), 503) from None
    except IntegrityError:
        raise APIError(
            "stream_exists",
            f"an email stream for {body.host} already exists",
            409,
        ) from None
    return _to_model(stream, sync_status="queued")


@router.patch("/streams/{stream_id}/email-capture", response_model=StreamModel)
async def update_email_capture(stream_id: str, body: EmailCaptureUpdateRequest) -> StreamModel:
    """Update only the explicit, non-secret email capture policy."""
    stream = await update_email_capture_config(
        parse_uuid(stream_id),
        strategy=body.strategy,
        initial_backfill_count=body.initial_backfill_count,
    )
    if stream is None:
        raise APIError("not_found", f"stream {stream_id} not found", 404)
    if stream.kind != StreamKind.email:
        raise APIError("not_email_stream", "capture policy applies only to email streams", 400)
    statuses = await get_email_capture_statuses([stream.id])
    return _to_model(stream, statuses.get(stream.id))


@router.post("/streams/privacy", response_model=StreamModel)
async def create_privacy(body: PrivacyStreamCreateRequest) -> StreamModel:
    from lucid.ingest.streams.privacy import BASES

    try:
        stream = await connect_source(
            kind=StreamKind.privacy,
            url=BASES[body.environment],
            title="Privacy",
            config={
                "environment": body.environment,
                "history_start": body.history_start.isoformat(),
            },
            mode=StreamMode.capture,
            poll_interval_seconds=300,
            secret_value=body.token.get_secret_value(),
        )
    except SourceValidationError as exc:
        raise APIError("source_validation_failed", str(exc), 400) from None
    except SyncQueueError as exc:
        raise APIError("sync_queue_unavailable", str(exc), 503) from None
    except IntegrityError:
        raise APIError(
            "stream_exists", "Privacy is already connected for this environment.", 409
        ) from None
    return _to_model(stream, sync_status="queued")


@router.post("/streams/github", response_model=StreamModel)
async def create_github(body: GithubStreamCreateRequest) -> StreamModel:
    """Create a GitHub stream and store its token encrypted in the database."""
    try:
        stream = await connect_source(
            kind=StreamKind.github,
            url=f"https://api.github.com/repos/{body.owner_repo}",
            title=body.owner_repo,
            config={"repos": [body.owner_repo]},
            mode=_parse_mode(body.mode),
            secret_value=body.token,
        )
    except SourceValidationError as exc:
        raise APIError("source_validation_failed", str(exc), 400) from None
    except SyncQueueError as exc:
        raise APIError("sync_queue_unavailable", str(exc), 503) from None
    except IntegrityError:
        raise APIError(
            "stream_exists",
            f"a github stream for {body.owner_repo} already exists",
            409,
        ) from None
    return _to_model(stream, sync_status="queued")


@router.post("/streams/jira", response_model=StreamModel)
async def create_jira(body: JiraStreamCreateRequest) -> StreamModel:
    """Create a Jira stream and store its token encrypted in the database."""
    try:
        stream = await connect_source(
            kind=StreamKind.jira,
            url=body.site_url,
            title=f"{body.project} @ {body.site_url}",
            config={
                "site_url": body.site_url,
                "project": body.project,
                "email": body.email,
                "jql": body.jql,
            },
            mode=_parse_mode(body.mode),
            secret_value=body.token,
        )
    except SourceValidationError as exc:
        raise APIError("source_validation_failed", str(exc), 400) from None
    except SyncQueueError as exc:
        raise APIError("sync_queue_unavailable", str(exc), 503) from None
    except IntegrityError:
        raise APIError(
            "stream_exists",
            f"a jira stream for {body.site_url} already exists",
            409,
        ) from None
    return _to_model(stream, sync_status="queued")


@router.post("/streams/slack/oauth/start", response_model=SlackOAuthStartResponse)
async def slack_oauth_start() -> SlackOAuthStartResponse:
    """Start local-admin Slack OAuth; the browser receives no bearer token."""
    from lucid.ingest.streams.slack import slack_oauth_authorize_url

    try:
        return SlackOAuthStartResponse(authorize_url=slack_oauth_authorize_url())
    except RuntimeError as exc:
        raise APIError("slack_oauth_unconfigured", str(exc), 409) from None


@router.get("/streams/slack/oauth/callback", response_model=StreamModel)
async def slack_oauth_callback(code: str, state: str, error: str | None = None) -> StreamModel:
    """Finish OAuth and create a disabled Slack stream pending channel selection."""
    from lucid.ingest.streams.slack import SlackAPIError, exchange_slack_oauth_code

    if error:
        raise APIError("slack_oauth_denied", "Slack authorization was not completed", 400)
    try:
        exchange = await exchange_slack_oauth_code(code, state)
        stream = await create_stream(
            kind=StreamKind.slack,
            url=f"slack:workspace:{exchange.team_id}",
            title=exchange.team_name or exchange.team_id,
            config={
                "team_id": exchange.team_id,
                "team_name": exchange.team_name,
                "installing_user_id": exchange.user_id,
                "channel_ids": [],
                "channel_names": {},
            },
            poll_interval_seconds=900,
            mode=StreamMode.capture,
            secret_value=exchange.token,
            enabled=False,
        )
        return _to_model(stream)
    except (SlackAPIError, ValueError) as exc:
        code = exc.code if isinstance(exc, SlackAPIError) else "invalid_state"
        raise APIError(
            "slack_oauth_failed",
            f"Slack authorization failed: {code}",
            400,
        ) from None
    except RuntimeError as exc:
        raise APIError("slack_oauth_unconfigured", str(exc), 409) from None
    except IntegrityError:
        raise APIError(
            "stream_exists", "a Slack stream for this workspace already exists", 409
        ) from None


@router.patch("/streams/{stream_id}/slack-channels", response_model=StreamModel)
async def select_slack_channels(stream_id: str, body: SlackChannelSelectionRequest) -> StreamModel:
    """Validate an explicit channel allow-list and activate a Slack stream."""
    from lucid.ingest.streams.slack import SlackAPIError
    from lucid.ingest.streams.slack import select_slack_channels as configure

    try:
        stream = await configure(
            parse_uuid(stream_id), body.channel_ids, mode=_parse_mode(body.mode)
        )
    except SlackAPIError:
        raise APIError(
            "slack_channel_invalid",
            "Slack channel setup failed. Check channel access and retry.",
            400,
        ) from None
    except SyncQueueError as exc:
        raise APIError("sync_queue_unavailable", str(exc), 503) from None
    if stream is None:
        raise APIError("not_found", f"stream {stream_id} not found", 404)
    if stream.kind != StreamKind.slack:
        raise APIError("not_slack_stream", "channel selection applies only to Slack streams", 400)
    return _to_model(stream, sync_status="queued")


@router.patch("/streams/{stream_id}", response_model=StreamModel)
async def update(stream_id: str, body: StreamUpdateRequest) -> StreamModel:
    """Enable/disable a stream, change its poll interval, or change its mode."""
    mode = _parse_mode(body.mode)
    stream_id_parsed = parse_uuid(stream_id)
    if body.poll_interval_seconds is not None or body.enabled is True:
        streams = await get_streams()
        existing = next((item for item in streams if item.id == stream_id_parsed), None)
        if existing is not None and existing.kind == StreamKind.teller and body.enabled:
            raise APIError("source_retired", "This historical source cannot be enabled.", 409)
        if (
            existing is not None
            and existing.kind == StreamKind.slack
            and body.poll_interval_seconds is not None
        ):
            from lucid.config import settings

            if body.poll_interval_seconds < settings.slack_snapshot_interval_seconds:
                raise APIError(
                    "slack_interval_too_short",
                    "Slack snapshots may run no more often than every 15 minutes",
                    400,
                )
    stream = await update_stream(
        stream_id_parsed,
        enabled=body.enabled,
        poll_interval_seconds=body.poll_interval_seconds,
        mode=mode,
    )
    if stream is None:
        raise APIError("not_found", f"stream {stream_id} not found", 404)
    return _to_model(stream)


@asynccontextmanager
async def _idle_for_mutation(sid):
    stream = next((stream for stream in await get_streams() if stream.id == sid), None)
    if stream is None:
        raise APIError("not_found", f"stream {sid} not found", 404)
    if stream.kind == StreamKind.plaid:
        # A live poll has the Item token and can still write observations or cursors.
        async with stream_poll_lock(sid) as acquired:
            if not acquired:
                raise APIError("poll_running", "A sync is running. Retry after it finishes.", 409)
            yield
    else:
        yield


@router.delete("/streams/{stream_id}")
async def delete(stream_id: str) -> dict:
    """Unsubscribe from a stream. Existing documents are retained but unlinked."""
    sid = parse_uuid(stream_id)
    async with _idle_for_mutation(sid):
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
    if not can_sync(stream):
        raise APIError(
            "source_inactive", "Complete source setup and enable it before syncing.", 409
        )
    if stream.kind == StreamKind.plaid and (scope := selected_scope()):
        from lucid.ingest.streams import plaid_client

        try:
            matching = (
                scoped_poll_queue(stream) is not None
                and plaid_client.settings.plaid_environment == scope.environment
                and stream.config.get("profile") == plaid_client.profile()
            )
        except plaid_client.PlaidError:
            matching = False
        if not matching:
            raise APIError(
                "source_inactive", "This Plaid connection needs its original profile.", 409
            )
        try:
            await enqueue_stream_poll(stream)
        except SyncQueueError as exc:
            raise APIError("sync_unavailable", str(exc), 503) from None
        return _to_model(stream, sync_status=(await sync_statuses([stream]))[stream.id])
    if stream.kind == StreamKind.rss:
        await poll_rss_stream(stream)
    else:
        from lucid.workers.streams import poll_stream

        await poll_stream(stream_id=str(stream.id))
    # Re-fetch after poll so last_polled_at and other timestamps are current.
    streams = await get_streams()
    updated = next((s for s in streams if s.id == sid), stream)
    return _to_model(updated)


@router.post("/streams/{stream_id}/reset-cursor")
async def reset_cursor(stream_id: str) -> dict:
    """Clear the stored stream cursor so the next poll re-fetches from the source."""
    sid = parse_uuid(stream_id)
    async with _idle_for_mutation(sid):
        await reset_stream_cursor(sid)
    return {"cursor_reset": True}

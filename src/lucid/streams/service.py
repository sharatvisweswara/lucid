"""Stream service — CRUD and ingest helpers for RSS/email streams."""

import asyncio
import contextlib
import logging
import re
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import case, func, select, text, update
from sqlalchemy.exc import IntegrityError

from lucid.activity.recording import observe, outcome, sync
from lucid.config import settings
from lucid.db import async_session, engine
from lucid.ingest.acquire import AcquiredContent
from lucid.ingest.service import ingest_and_process, ingest_email_attachments
from lucid.ingest.streams.email_capture import EmailCaptureConfig, EmailCaptureStrategy
from lucid.ingest.streams.imap import decode_mail_header
from lucid.models.knowledge import (
    Document,
    DocumentStatus,
    EncryptedSecret,
    Stream,
    StreamKind,
    StreamMode,
    StreamTriageLedger,
    TriageDisposition,
)
from lucid.secrets import create_encrypted_secret, reveal_encrypted_secret

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class EmailCaptureResult:
    """Outcome details needed for accurate selective-poll observability."""

    indexed: bool
    body_fetched: bool
    ready: bool | None = None


@dataclass(frozen=True)
class EmailCaptureStatus:
    """Grouped, secret-free status displayed for an email stream."""

    skipped_count: int = 0
    pending_count: int = 0
    oldest_skipped_checked_at: datetime | None = None
    most_recent_signal_matched_at: datetime | None = None


@asynccontextmanager
async def stream_poll_lock(stream_id: uuid.UUID):
    """Acquire a PostgreSQL session-level advisory lock for one stream poll.

    Yields True if the lock was acquired (safe to poll), False if another poll
    is already running for this stream.  The lock is released automatically
    when the context exits, even on error.

    Using a dedicated connection keeps the advisory lock alive for the full
    duration of the poll regardless of session-pool churn.
    """
    # Fold the 128-bit UUID into a positive 63-bit bigint for pg_advisory_lock.
    lock_key = stream_id.int % (2**63)
    async with engine.connect() as conn:
        # Session-level locks survive commits. Keep the dedicated lock connection
        # outside a transaction while the poll performs network/model work.
        conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
        result = await conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": lock_key})
        acquired = bool(result.scalar())
        try:
            yield acquired
        finally:
            if acquired:
                await conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": lock_key})


# Strips anything after AUTH/LOGIN/PLAIN keywords (to remove credentials from error strings)
_AUTH_PATTERN = re.compile(r"(?i)\b(auth|login|plain)\b.*", re.DOTALL)
# Strips base64-looking blobs (≥40 chars of base64 alphabet)
_BASE64_PATTERN = re.compile(r"[A-Za-z0-9+/=]{40,}")


def _sanitize_error(error: str) -> str:
    """Remove credentials and base64 blobs from error messages before storing."""
    sanitized = _AUTH_PATTERN.sub("[redacted]", error)
    sanitized = _BASE64_PATTERN.sub("[redacted]", sanitized)
    return sanitized[:2000]


async def _tag_stream_document(
    document_id: uuid.UUID,
    stream_id: uuid.UUID,
    external_id: str,
) -> None:
    """Attach stream identity to a document and extract any resolved references."""
    from lucid.graph.service import extract_cross_source_links

    async with async_session() as session:
        await session.execute(
            update(Document)
            .where(Document.id == document_id)
            .values(stream_id=stream_id, external_id=external_id)
        )
        doc = await session.get(Document, document_id)
        if doc is not None:
            await extract_cross_source_links(session, document_id, doc.normalized_content or "")
        await session.commit()


async def ingest_stream_item(
    acquired: AcquiredContent,
    source_name: str,
    stream_id: uuid.UUID,
    external_id: str,
) -> uuid.UUID:
    """Ingest a stream item, deduplicating by (stream_id, external_id) then by URL.

    Pre-flight checks (in order):
    1. (stream_id, external_id) match — already tagged for this stream.
    2. source_meta['url'] match — same URL ingested via another stream or manually.

    In case 2 the existing document is tagged with this stream's (stream_id, external_id)
    so subsequent polls skip it via check 1. RSS entries are the exception: if a
    newly acquired entry provides a title that differs from the stored document,
    reprocess it so older publisher-shell titles can be corrected in place.

    After ingest, patches stream_id/external_id unconditionally (even on failed status)
    so the item is not re-ingested on the next poll.
    """
    url = acquired.meta.get("url") or acquired.meta.get("original_link")

    existing_id: uuid.UUID | None = None
    existing_title: str | None = None
    async with async_session() as session:
        result = await session.execute(
            select(Document.id, Document.title).where(
                Document.stream_id == stream_id,
                Document.external_id == external_id,
            )
        )
        existing = result.one_or_none()
        if existing is not None:
            existing_id, existing_title = existing

        if existing_id is None and url:
            from sqlalchemy import or_

            url_result = await session.execute(
                select(Document.id, Document.title).where(
                    or_(
                        Document.url == url,
                        Document.source_meta["url"].as_string() == url,
                        Document.source_meta["original_link"].as_string() == url,
                    )
                )
            )
            existing = url_result.one_or_none()
            if existing is not None:
                existing_id, existing_title = existing

    if existing_id is not None:
        rss_entry_title = str(acquired.meta.get("rss_entry_title") or "").strip()
        if source_name == "rss" and rss_entry_title and rss_entry_title != existing_title:
            from lucid.ingest.service import reprocess_document_from_stream

            result = await reprocess_document_from_stream(existing_id, acquired)
            if result is not None:
                return result[0]
        observe("unchanged")
        return existing_id

    doc_id, _status = await ingest_and_process(acquired, source_name)

    try:
        await _tag_stream_document(doc_id, stream_id, external_id)
    except IntegrityError:
        # Race condition: another worker tagged the same (stream_id, external_id) between
        # our pre-flight check and our patch. Return the existing document.
        async with async_session() as session:
            result = await session.execute(
                select(Document.id).where(
                    Document.stream_id == stream_id,
                    Document.external_id == external_id,
                )
            )
            existing_id = result.scalar_one_or_none()
            if existing_id is not None:
                return existing_id

    return doc_id


def _default_mode(kind: StreamKind) -> StreamMode:
    """Return the default mode for a stream kind: rss → inbox, others → capture."""
    return StreamMode.inbox if kind == StreamKind.rss else StreamMode.capture


async def upsert_stream_item(
    acquired: AcquiredContent,
    source_name: str,
    stream_id: uuid.UUID,
    external_id: str,
) -> uuid.UUID:
    """Ingest or reprocess a mutable stream item, keeping the same document id.

    For insert-only streams (RSS, email) use :func:`ingest_stream_item` instead.

    - If (stream_id, external_id) does not exist → create a new document.
    - If it exists → clear derived rows and re-run the pipeline with the new
      ``AcquiredContent``.

    Returns the (stable) document id.
    """
    from lucid.ingest.service import reprocess_document_from_stream

    async with async_session() as session:
        result = await session.execute(
            select(Document.id).where(
                Document.stream_id == stream_id,
                Document.external_id == external_id,
            )
        )
        existing_id = result.scalar_one_or_none()

    if existing_id is not None:
        result = await reprocess_document_from_stream(existing_id, acquired)
        if result is not None:
            return result[0]
        # Fall through to create if reprocess somehow failed (doc deleted mid-flight)

    if source_name == "plaid":
        # The Plaid poll lock serializes this key. Keep the identity across
        # cancellation of in-flight indexing so the next attempt repairs this row.
        doc_id, _ = await ingest_and_process(
            acquired, source_name, stream_identity=(stream_id, external_id)
        )
        return doc_id

    doc_id, _status = await ingest_and_process(acquired, source_name)

    try:
        await _tag_stream_document(doc_id, stream_id, external_id)
    except IntegrityError:
        # Concurrent poll won the race. Delete the orphaned document we just
        # created (stream_id/external_id were never set on it) and return the
        # winner's id instead.
        async with async_session() as session:
            result = await session.execute(
                select(Document.id).where(
                    Document.stream_id == stream_id,
                    Document.external_id == external_id,
                )
            )
            existing_id = result.scalar_one_or_none()
            if existing_id is not None:
                from sqlalchemy import delete as sa_delete

                await session.execute(sa_delete(Document).where(Document.id == doc_id))
                await session.commit()
                log.debug(
                    "upsert_stream_item: deleted orphan %s, returning winner %s for %s/%s",
                    doc_id,
                    existing_id,
                    stream_id,
                    external_id,
                )
                return existing_id

    return doc_id


async def create_stream(
    kind: StreamKind,
    url: str,
    title: str | None = None,
    config: dict | None = None,
    poll_interval_seconds: int | None = None,
    mode: StreamMode | None = None,
    secret_value: str | None = None,
    enabled: bool = True,
    session=None,
) -> Stream:
    """Create a new stream subscription. Raises IntegrityError if (kind, url) already exists."""
    from lucid.config import settings

    interval = poll_interval_seconds or settings.stream_poll_interval_seconds
    resolved_mode = mode if mode is not None else _default_mode(kind)

    if session is None:
        async with async_session() as owned_session:
            stream = await create_stream(
                kind=kind,
                url=url,
                title=title,
                config=config,
                poll_interval_seconds=interval,
                mode=resolved_mode,
                secret_value=secret_value,
                enabled=enabled,
                session=owned_session,
            )
            await owned_session.commit()
            return stream
    secret = None
    if secret_value:
        secret = await create_encrypted_secret(secret_value, session=session)
    stream = Stream(
        kind=kind,
        mode=resolved_mode,
        url=url,
        title=title,
        config=config,
        secret_id=secret.id if secret is not None else None,
        poll_interval_seconds=interval,
        enabled=enabled,
    )
    session.add(stream)
    await session.flush()
    return stream


async def get_streams(
    kind: StreamKind | None = None,
    enabled_only: bool = False,
) -> list[Stream]:
    """Return all streams, optionally filtered by kind and/or enabled status."""
    async with async_session() as session:
        stmt = select(Stream)
        if kind is not None:
            stmt = stmt.where(Stream.kind == kind)
        if enabled_only:
            stmt = stmt.where(Stream.enabled.is_(True))
        result = await session.execute(stmt)
        return list(result.scalars().all())


async def get_email_capture_statuses(
    stream_ids: list[uuid.UUID],
) -> dict[uuid.UUID, EmailCaptureStatus]:
    """Return all requested email capture summaries in one grouped ledger query."""
    if not stream_ids:
        return {}

    async with async_session() as session:
        result = await session.execute(
            select(
                StreamTriageLedger.stream_id,
                func.count()
                .filter(StreamTriageLedger.disposition == TriageDisposition.skipped)
                .label("skipped_count"),
                func.count()
                .filter(StreamTriageLedger.disposition == TriageDisposition.pending)
                .label("pending_count"),
                func.min(
                    case(
                        (
                            StreamTriageLedger.disposition == TriageDisposition.skipped,
                            StreamTriageLedger.last_signal_checked_at,
                        ),
                        else_=None,
                    )
                ).label("oldest_skipped_checked_at"),
                func.max(StreamTriageLedger.signal_matched_at).label(
                    "most_recent_signal_matched_at"
                ),
            )
            .where(StreamTriageLedger.stream_id.in_(stream_ids))
            .group_by(StreamTriageLedger.stream_id)
        )
        return {
            row.stream_id: EmailCaptureStatus(
                skipped_count=row.skipped_count,
                pending_count=row.pending_count,
                oldest_skipped_checked_at=row.oldest_skipped_checked_at,
                most_recent_signal_matched_at=row.most_recent_signal_matched_at,
            )
            for row in result
        }


async def update_email_capture_config(
    stream_id: uuid.UUID,
    *,
    strategy: EmailCaptureStrategy,
    initial_backfill_count: int | None = None,
) -> Stream | None:
    """Replace only an email stream's validated capture policy.

    The dedicated API endpoint deliberately cannot touch credentials or other
    connector configuration. Explicit capture-all promotion makes eligible
    skipped mail durable pending work while leaving missing locations skipped.
    """
    from lucid.ingest.streams.email_capture import parse_email_capture_config
    from lucid.models.knowledge import EmailMessageLocation

    async with async_session() as session:
        stream = await session.get(Stream, stream_id)
        if stream is None or stream.kind != StreamKind.email:
            return stream
        previous = parse_email_capture_config(stream.config)
        config = EmailCaptureConfig(
            strategy=strategy,
            initial_backfill_count=(
                previous.initial_backfill_count
                if initial_backfill_count is None
                else initial_backfill_count
            ),
        )
        stream.config = {
            **(stream.config or {}),
            "email_capture": config.model_dump(mode="json"),
        }
        if (
            previous.strategy == EmailCaptureStrategy.starred
            and config.strategy == EmailCaptureStrategy.all
        ):
            present_location = (
                select(EmailMessageLocation.id)
                .where(
                    EmailMessageLocation.ledger_id == StreamTriageLedger.id,
                    EmailMessageLocation.present.is_(True),
                )
                .exists()
            )
            await session.execute(
                update(StreamTriageLedger)
                .where(
                    StreamTriageLedger.stream_id == stream_id,
                    StreamTriageLedger.disposition == TriageDisposition.skipped,
                    present_location,
                )
                .values(
                    disposition=TriageDisposition.pending,
                    next_capture_retry_at=None,
                )
            )
        await session.commit()
        await session.refresh(stream)
        return stream


async def update_stream(
    stream_id: uuid.UUID,
    *,
    enabled: bool | None = None,
    poll_interval_seconds: int | None = None,
    mode: StreamMode | None = None,
) -> Stream | None:
    """Enable/disable a stream, change its poll interval, or change its mode.

    Only the provided fields are changed. Returns the updated Stream, or None if
    no stream exists with the given id.
    """
    async with async_session() as session:
        stream = await session.get(Stream, stream_id)
        if stream is None:
            return None
        if enabled is not None:
            stream.enabled = enabled
        if poll_interval_seconds is not None:
            stream.poll_interval_seconds = poll_interval_seconds
        if mode is not None:
            stream.mode = mode
        await session.commit()
        await session.refresh(stream)
        return stream


async def delete_stream(stream_id: uuid.UUID) -> None:
    """Delete a stream by id. Documents are retained but unlinked (stream_id → NULL)."""
    async with async_session() as session:
        stream = await session.get(Stream, stream_id)
        if stream is not None:
            if stream.secret_id is not None:
                secret = await session.get(EncryptedSecret, stream.secret_id)
                if secret is not None:
                    await session.delete(secret)
            await session.delete(stream)
            await session.commit()


async def resolve_stream_secret(stream: Stream, *, legacy_account: str) -> str | None:
    """Resolve a stream secret from the encrypted store, with keyring fallback."""
    if stream.secret_id is not None:
        return await reveal_encrypted_secret(stream.secret_id)

    config = stream.config or {}
    secret_ref = config.get("secret_ref", "")
    if not secret_ref:
        return None

    import keyring  # noqa: PLC0415

    return keyring.get_password(secret_ref, legacy_account) or None


async def reset_stream_cursor(stream_id: uuid.UUID) -> None:
    """Clear the ETag/Last-Modified/UID cursor for a stream."""
    async with async_session() as session:
        await session.execute(update(Stream).where(Stream.id == stream_id).values(cursor=None))
        await session.commit()


async def update_stream_cursor(stream_id: uuid.UUID, cursor: dict) -> None:
    """Persist a new cursor dict for a stream."""
    async with async_session() as session:
        await session.execute(update(Stream).where(Stream.id == stream_id).values(cursor=cursor))
        await session.commit()


async def record_stream_failure(
    stream_id: uuid.UUID,
    error: str,
    threshold: int,
    *,
    disable_on_threshold: bool = True,
) -> None:
    """Increment consecutive_failures and store sanitized error.

    At or above threshold, the stream is disabled unless the caller reports a
    partial failure: healthy scopes must keep polling while failed scopes retry.
    Use for transport or scoped-provider failures, not per-entry content failures.
    """
    outcome(failed=True)
    sanitized = _sanitize_error(error)

    async with async_session() as session:
        stream = await session.get(Stream, stream_id)
        if stream is None:
            return

        stream.consecutive_failures += 1
        stream.last_error = sanitized

        if not disable_on_threshold:
            stream.last_polled_at = datetime.now(UTC)
        if disable_on_threshold and stream.consecutive_failures >= threshold:
            stream.enabled = False
            log.warning(
                "stream %s disabled after %d failures: %s",
                stream_id,
                stream.consecutive_failures,
                sanitized[:120],
            )

        await session.commit()


async def record_stream_success(stream_id: uuid.UUID) -> None:
    """Reset failure counter and update last_success_at on a successful poll."""
    from datetime import datetime

    outcome()
    async with async_session() as session:
        await session.execute(
            update(Stream)
            .where(Stream.id == stream_id)
            .values(
                consecutive_failures=0,
                last_error=None,
                last_success_at=datetime.now(UTC),
                last_polled_at=datetime.now(UTC),
            )
        )
        await session.commit()


async def disable_stream_immediately(stream_id: uuid.UUID, reason: str) -> None:
    """Disable a stream immediately without incrementing consecutive_failures.

    Use for auth failures — the account could be locked out if we keep retrying,
    and the failure count is misleading when the issue is a bad credential.
    """
    outcome(failed=True, message_key="unavailable")
    sanitized = _sanitize_error(reason)

    async with async_session() as session:
        stream = await session.get(Stream, stream_id)
        if stream is None:
            return
        stream.enabled = False
        stream.last_error = sanitized
        await session.commit()

    log.warning(
        "stream %s disabled immediately (auth failure): %s",
        stream_id,
        sanitized[:120],
    )


@sync
async def poll_email_stream(stream: Stream) -> None:
    """Poll an email stream: find new UIDs, triage each message, ingest admitted ones.

    Triage runs before ingest so junk never reaches the LLM enrichment pipeline.
    The ledger is the dedup store — a message seen in any prior poll is skipped
    regardless of its prior disposition.

    Auth failure → disable_stream_immediately (NOT record_stream_failure).
    """
    async with stream_poll_lock(stream.id) as acquired:
        if not acquired:
            outcome(skipped=True, message_key="duplicate")
            log.info("email stream %s: poll already in progress, skipping", stream.id)
            return
        async with async_session() as session:
            enabled = await session.scalar(select(Stream.enabled).where(Stream.id == stream.id))
        if not enabled:
            outcome(skipped=True, message_key="unavailable")
            log.info("email stream %s: disabled before poll, skipping", stream.id)
            return
        await _poll_email_stream(stream)


async def _poll_email_stream(stream: Stream) -> None:
    """Dispatch email polling by the explicit, privacy-preserving capture policy."""
    from lucid.ingest.streams.email_capture import (
        EmailCaptureStrategy,
        parse_email_capture_config,
    )

    capture_config = parse_email_capture_config(stream.config)
    if capture_config.strategy == EmailCaptureStrategy.all:
        await _poll_all_email_stream(stream)
        return
    await _poll_selective_email_stream(
        stream, initial_backfill_count=capture_config.initial_backfill_count
    )


async def _poll_all_email_stream(stream: Stream) -> None:
    from lucid.ingest.streams.imap import (
        acquire_email_message,
        connect_imap,
        external_id_for_message,
        poll_imap_mailbox,
    )
    from lucid.ingest.streams.triage import POLICY_VERSION, triage_email_message
    from lucid.models.knowledge import TriageDisposition
    from lucid.triage.service import (
        document_id_for_stream_item,
        get_email_triage_config,
        ledger_entry_exists,
        update_ledger_document_id,
        write_ledger_entry,
    )

    config = stream.config or {}
    password = await resolve_stream_secret(stream, legacy_account=config.get("username", ""))
    if not password:
        log.error("email stream %s: no stored password found", stream.id)
        await disable_stream_immediately(stream.id, "No stored password found")
        return

    try:
        conn = await connect_imap(config, password)
    except PermissionError as exc:
        await disable_stream_immediately(stream.id, str(exc))
        return
    except Exception as exc:
        log.exception("email stream %s: IMAP connect failed", stream.id)
        await record_stream_failure(stream.id, str(exc), threshold=5)
        return

    triage_cfg = await get_email_triage_config(stream.id)

    try:
        import email as _email

        cursor = stream.cursor or {}
        mailboxes = config.get("mailboxes", ["INBOX"])

        for mailbox in mailboxes:
            mailbox_cursor = cursor.get(mailbox, {})
            try:
                uids, new_uidvalidity, new_highest_uid = await poll_imap_mailbox(
                    conn, mailbox, mailbox_cursor
                )
            except Exception as exc:
                log.exception(
                    "email stream %s: poll_imap_mailbox failed for %r", stream.id, mailbox
                )
                await record_stream_failure(stream.id, str(exc), threshold=5)
                continue

            observe("discovered", len(uids))
            for uid in uids:
                try:
                    await conn.select(mailbox)
                    fetch_resp = await conn.uid("FETCH", str(uid), "(INTERNALDATE BODY.PEEK[])")
                    if fetch_resp.result != "OK" or len(fetch_resp.lines) < 2:
                        observe("item_errors")
                        log.warning("email stream %s: UID FETCH failed for uid=%d", stream.id, uid)
                    else:
                        observe("body_fetches")
                        raw_rfc822 = bytes(fetch_resp.lines[1])
                        msg = _email.message_from_bytes(raw_rfc822)
                        external_id = external_id_for_message(msg, uid, new_uidvalidity)

                        # Ledger dedup: skip if seen in any prior poll
                        if await ledger_entry_exists(stream.id, external_id):
                            observe("unchanged")
                            log.debug(
                                "email stream %s: uid=%d already in ledger, skipping",
                                stream.id,
                                uid,
                            )
                        else:
                            # Back-compat: message ingested before triage existed; record and skip
                            existing_doc_id = await document_id_for_stream_item(
                                stream.id, external_id
                            )
                            if existing_doc_id is not None:
                                await write_ledger_entry(
                                    stream_id=stream.id,
                                    external_id=external_id,
                                    disposition=TriageDisposition.indexed,
                                    decided_by_rule="pre_triage",
                                    policy_version=POLICY_VERSION,
                                    document_id=existing_doc_id,
                                )
                            else:
                                from lucid.ingest.streams.imap import receipt_metadata

                                await _triage_and_ingest(
                                    receipt=receipt_metadata(fetch_resp.lines, uid),
                                    msg=msg,
                                    raw_rfc822=raw_rfc822,
                                    stream=stream,
                                    mailbox=mailbox,
                                    uid=uid,
                                    uidvalidity=new_uidvalidity,
                                    external_id=external_id,
                                    triage_cfg=triage_cfg,
                                    triage_email_message=triage_email_message,
                                    write_ledger_entry=write_ledger_entry,
                                    update_ledger_document_id=update_ledger_document_id,
                                    acquire_email_message=acquire_email_message,
                                    policy_version=POLICY_VERSION,
                                )
                except Exception:
                    observe("item_errors")
                    log.exception(
                        "email stream %s: fetch/triage/ingest failed for uid=%d", stream.id, uid
                    )

                # Advance cursor per-message regardless of outcome so a failed
                # message doesn't block subsequent ones on retry.
                cursor = {**cursor, mailbox: {"uidvalidity": new_uidvalidity, "highest_uid": uid}}
                await update_stream_cursor(stream.id, cursor)

        await record_stream_success(stream.id)

    finally:
        with contextlib.suppress(Exception):
            await conn.logout()


async def _poll_selective_email_stream(stream: Stream, *, initial_backfill_count: int) -> None:
    """Discover/recheck/capture selective mail without downloading skipped bodies."""
    from lucid.ingest.streams.email_capture import validate_watched_mailboxes
    from lucid.ingest.streams.imap import connect_imap, poll_imap_metadata, refresh_imap_flags
    from lucid.triage.service import (
        claim_pending_email_captures,
        mark_stale_email_locations,
        record_email_location_recheck,
        select_skipped_email_locations,
        upsert_email_metadata,
    )

    config = stream.config or {}
    password = await resolve_stream_secret(stream, legacy_account=config.get("username", ""))
    if not password:
        await disable_stream_immediately(stream.id, "No stored password found")
        return
    try:
        mailboxes = validate_watched_mailboxes(config.get("mailboxes", ["INBOX"]))
        conn = await connect_imap(config, password)
    except PermissionError as exc:
        await disable_stream_immediately(stream.id, str(exc))
        return
    except Exception as exc:
        log.exception("email stream %s: selective IMAP setup failed", stream.id)
        await record_stream_failure(stream.id, str(exc), threshold=5)
        return

    cursor = stream.cursor or {}
    capture_budget = settings.imap_capture_batch_size
    summary = {
        "new_metadata": 0,
        "skipped_new": 0,
        "rechecked": 0,
        "reopened": 0,
        "pending_retried": 0,
        "indexed": 0,
        "captured": 0,
        "metadata_fetches": 0,
        "body_fetches": 0,
        "missing_locations": 0,
        "metadata_backlog": 0,
        "skipped_backlog": 0,
        "pending_backlog": 0,
        "item_errors": 0,
    }
    stream_failed = False
    stream_error: str | None = None

    try:
        pending = await claim_pending_email_captures(stream.id, limit=capture_budget)
        summary["pending_retried"] = len(pending)
        for claim in pending:
            capture = await _capture_pending_email(stream, claim, conn=conn)
            summary["body_fetches"] += int(capture.body_fetched)
            if capture.ready is True:
                summary["indexed"] += 1
            elif not capture.indexed or capture.ready is False:
                summary["item_errors"] += 1
            else:
                summary["captured"] += 1
        capture_budget -= len(pending)

        for mailbox in mailboxes:
            try:
                mailbox_cursor = cursor.get(mailbox, {})
                result = await poll_imap_metadata(
                    conn,
                    mailbox,
                    mailbox_cursor,
                    initial_backfill_count=initial_backfill_count,
                    metadata_batch_size=settings.imap_new_metadata_batch_size,
                )
                current_uidvalidity = result.cursor["uidvalidity"]
                # Do this even when the cursor was manually reset: persisted
                # locations still carry their namespace and must not survive a
                # reset into a different UIDVALIDITY epoch.
                summary["missing_locations"] += await mark_stale_email_locations(
                    stream.id, mailbox, current_uidvalidity
                )
                summary["metadata_fetches"] += len(result.records)
                summary["metadata_backlog"] += len(result.cursor["pending_metadata_uids"])
                for record in result.records:
                    await upsert_email_metadata(stream.id, record)
                    summary["new_metadata"] += 1
                    # A new selective row is privacy-safe unless it was immediately flagged.
                    # The later capture claim remains the single decision point for body work.
                    if "\\flagged" not in {flag.casefold() for flag in record.flags}:
                        summary["skipped_new"] += 1
                cursor = {**cursor, mailbox: result.cursor}
                await update_stream_cursor(stream.id, cursor)
            except Exception as exc:
                stream_failed = True
                stream_error = stream_error or str(exc)
                log.exception(
                    "email stream %s: metadata poll failed for mailbox %r", stream.id, mailbox
                )

        rechecks = await select_skipped_email_locations(
            stream.id, limit=settings.imap_signal_recheck_batch_size
        )
        summary["skipped_backlog"] = len(rechecks)
        grouped: dict[tuple[str, int], list] = {}
        for location in rechecks:
            grouped.setdefault((location.mailbox, location.uidvalidity), []).append(location)
        for (mailbox, uidvalidity), locations in grouped.items():
            try:
                flags_by_uid = await refresh_imap_flags(
                    conn,
                    mailbox,
                    uidvalidity,
                    [location.uid for location in locations],
                )
                for location in locations:
                    flags = flags_by_uid.get(location.uid)
                    await record_email_location_recheck(location.id, flags)
                    summary["rechecked"] += 1
                    if flags is None:
                        summary["missing_locations"] += 1
                    elif "\\flagged" in {flag.casefold() for flag in flags}:
                        summary["reopened"] += 1
            except Exception as exc:
                stream_failed = True
                stream_error = stream_error or str(exc)
                log.exception(
                    "email stream %s: signal recheck failed for mailbox %r", stream.id, mailbox
                )

        if capture_budget:
            pending = await claim_pending_email_captures(stream.id, limit=capture_budget)
            for claim in pending:
                capture = await _capture_pending_email(stream, claim, conn=conn)
                summary["body_fetches"] += int(capture.body_fetched)
                if capture.ready is True:
                    summary["indexed"] += 1
                elif not capture.indexed or capture.ready is False:
                    summary["item_errors"] += 1
                else:
                    summary["captured"] += 1
        if stream_failed:
            await record_stream_failure(
                stream.id,
                stream_error or "selective IMAP poll failed",
                threshold=5,
            )
        else:
            await record_stream_success(stream.id)
        for key, count in summary.items():
            if key != "pending_backlog":  # Not measured by this bounded poll.
                observe(key, count)
        log.info("email stream %s: selective poll summary %s", stream.id, summary)
    finally:
        with contextlib.suppress(Exception):
            await conn.logout()


async def _observed_document_ready(document_id: uuid.UUID) -> bool | None:
    """Observability cannot equate a swallowed pipeline error with indexing success."""
    try:
        async with asyncio.timeout(0.5):
            async with async_session() as session:
                await session.execute(text("SET LOCAL statement_timeout = '350ms'"))
                await session.execute(text("SET LOCAL lock_timeout = '150ms'"))
                status = await session.scalar(
                    select(Document.status).where(Document.id == document_id)
                )
        if status == DocumentStatus.ready:
            return True
        return False if status == DocumentStatus.failed else None
    except Exception:
        return None


async def _capture_pending_email(stream: Stream, claim, *, conn) -> EmailCaptureResult:
    """Capture one claimed row, preserving the document-before-ledger crash boundary."""
    from lucid.ingest.streams.imap import (
        acquire_email_message,
        fetch_imap_message_body,
    )
    from lucid.triage.service import (
        complete_pending_email_capture,
        document_id_for_stream_item,
        fail_pending_email_capture,
    )

    body_fetched = False
    try:
        if claim.stream_id != stream.id:
            raise RuntimeError("Pending email claim belongs to a different stream")
        existing_document_id = await document_id_for_stream_item(stream.id, claim.external_id)
        if existing_document_id is not None:
            await complete_pending_email_capture(claim.ledger_id, existing_document_id)
            return EmailCaptureResult(
                indexed=True,
                body_fetched=False,
                ready=await _observed_document_ready(existing_document_id),
            )

        receipt = {}
        raw_rfc822 = await fetch_imap_message_body(
            conn,
            claim.mailbox,
            claim.uidvalidity,
            claim.uid,
            metadata=receipt,
        )
        body_fetched = True
        acquired = await acquire_email_message(raw_rfc822, stream.id, claim.uid, claim.uidvalidity)
        acquired.meta.update(receipt)
        acquired.meta.update(
            {
                # ``acquire_email_message`` retains the legacy mailbox-less
                # fallback for all-mode compatibility. Selective capture already
                # owns the canonical metadata identity, so persist that exact id.
                "external_id": claim.external_id,
                "capture_signal": "\\Flagged",
                "capture_mailbox": claim.mailbox,
            }
        )
        document_id = await ingest_stream_item(acquired, "email", stream.id, claim.external_id)
        await ingest_email_attachments(
            raw_rfc822,
            parent_document_id=document_id,
            parent_meta=acquired.meta,
        )
        await complete_pending_email_capture(claim.ledger_id, document_id)
        return EmailCaptureResult(
            indexed=True,
            body_fetched=True,
            ready=await _observed_document_ready(document_id),
        )
    except Exception as exc:
        # The ledger id is safe to log; exception persistence is bounded and no
        # message body or remote identifier is included in the poll summary.
        log.exception(
            "email stream %s: pending capture failed for ledger %d", stream.id, claim.ledger_id
        )
        await fail_pending_email_capture(claim.ledger_id, str(exc))
        return EmailCaptureResult(indexed=False, body_fetched=body_fetched)


async def _triage_and_ingest(
    msg,
    raw_rfc822: bytes,
    stream: Stream,
    mailbox: str,
    uid: int,
    uidvalidity: int,
    external_id: str,
    triage_cfg,
    triage_email_message,
    write_ledger_entry,
    update_ledger_document_id,
    acquire_email_message,
    policy_version: str,
    receipt: dict | None = None,
) -> None:
    """Run triage on one message and ingest if admitted."""
    from lucid.models.knowledge import TriageDisposition

    result = await triage_email_message(msg, triage_cfg)

    message_id_header = (msg.get("Message-ID") or "").strip()
    subject = decode_mail_header(msg.get("Subject") or "")
    # Always store subject for display. Also store re-fetch info for quarantined items.
    message_ref: dict = {"subject": subject} if subject else {}
    if receipt:
        message_ref.update(receipt)
    if result.disposition == TriageDisposition.quarantined and message_id_header:
        message_ref.update(
            {"message_id": message_id_header, "mailbox": mailbox, "uidvalidity": uidvalidity}
        )
    if not message_ref:
        message_ref = None  # type: ignore[assignment]

    ledger_id = await write_ledger_entry(
        stream_id=stream.id,
        external_id=external_id,
        disposition=result.disposition,
        decided_by_rule=result.decided_by_rule,
        policy_version=policy_version,
        scores=result.scores,
        labels=result.labels,
        classifier_version=result.classifier_version,
        message_ref=message_ref,
        shadow_decision=getattr(result, "shadow_decision", None),
    )

    if result.disposition == TriageDisposition.indexed:
        acquired = await acquire_email_message(raw_rfc822, stream.id, uid, uidvalidity)
        acquired.meta.update(receipt or {})
        try:
            doc_id = await ingest_stream_item(acquired, "email", stream.id, external_id)
            await ingest_email_attachments(
                raw_rfc822,
                parent_document_id=doc_id,
                parent_meta=acquired.meta,
            )
            await update_ledger_document_id(ledger_id, doc_id)
        except Exception:
            observe("item_errors")
            log.exception(
                "email stream %s: ingest failed for uid=%d (ledger_id=%d)",
                stream.id,
                uid,
                ledger_id,
            )
    elif result.disposition == TriageDisposition.quarantined:
        observe("quarantined")
        log.info(
            "email stream %s: quarantined uid=%d rule=%r labels=%s",
            stream.id,
            uid,
            result.decided_by_rule,
            result.labels,
        )
    elif result.disposition == TriageDisposition.rejected:
        observe("rejected")
        log.info(
            "email stream %s: rejected uid=%d rule=%r",
            stream.id,
            uid,
            result.decided_by_rule,
        )


@sync
async def poll_rss_stream(stream: Stream) -> None:
    """Poll an RSS stream, ingest new entries, and advance the cursor.

    Ingest is synchronous (no separate queue) — the ETag cursor is advanced only after
    all entries have been tagged, preventing re-ingestion on crash/restart.
    """
    async with stream_poll_lock(stream.id) as acquired:
        if not acquired:
            outcome(skipped=True, message_key="duplicate")
            log.info("rss stream %s: poll already in progress, skipping", stream.id)
            return
        await _poll_rss_stream(stream)


async def _poll_rss_stream(stream: Stream) -> None:
    from datetime import datetime

    from lucid.ingest.streams.rss import (
        acquire_rss_entry,
        fetch_feed,
        rss_entry_external_id,
    )

    cursor = stream.cursor or {}
    etag = cursor.get("etag")
    last_modified = cursor.get("last_modified")

    try:
        entries, new_etag, new_last_modified, not_modified = await fetch_feed(
            stream.url,
            etag=etag,
            last_modified=last_modified,
        )
    except Exception as exc:
        log.exception("feed fetch failed for stream %s", stream.id)
        await record_stream_failure(stream.id, str(exc), threshold=5)
        return

    if not_modified:
        outcome(message_key="not_modified")
        async with async_session() as session:
            await session.execute(
                update(Stream)
                .where(Stream.id == stream.id)
                .values(last_polled_at=datetime.now(UTC))
            )
            await session.commit()
        return

    observe("discovered", len(entries))
    for entry in entries:
        external_id = rss_entry_external_id(entry)
        if external_id is None:
            observe("skipped")
            log.debug("stream %s: skipping entry with no stable id", stream.id)
            continue

        try:
            acquired = await acquire_rss_entry(entry, stream)
        except Exception:
            observe("item_errors")
            log.exception("stream %s: acquire failed for entry %s", stream.id, external_id)
            continue

        try:
            await ingest_stream_item(acquired, "rss", stream.id, external_id)
        except Exception:
            observe("item_errors")
            log.exception("stream %s: ingest failed for entry %s", stream.id, external_id)

    # Advance cursor only after all entries are processed
    new_cursor = dict(cursor)
    if new_etag is not None:
        new_cursor["etag"] = new_etag
    if new_last_modified is not None:
        new_cursor["last_modified"] = new_last_modified

    await update_stream_cursor(stream.id, new_cursor)
    await record_stream_success(stream.id)

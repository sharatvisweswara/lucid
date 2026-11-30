"""Triage service — ledger queries and quarantine admit flow."""

from __future__ import annotations

import base64
import contextlib
import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, cast

from sqlalchemy import select, text, update

if TYPE_CHECKING:
    from lucid.ingest.streams.triage import TriageScores

from lucid.db import async_session
from lucid.models.knowledge import (
    Document,
    EmailMessageLocation,
    EmailTriageConfig,
    Source,
    Stream,
    StreamKind,
    StreamMode,
    StreamTriageLedger,
    Summary,
    TriageDisposition,
)

log = logging.getLogger(__name__)

# Omitted metadata means preserve; explicit None deliberately clears a rerun.
_SHADOW_UNSET = object()


@dataclass(frozen=True)
class EmailCaptureClaim:
    """One pending selective-email item claimed for body capture."""

    ledger_id: int
    stream_id: uuid.UUID
    external_id: str
    mailbox: str
    uidvalidity: int
    uid: int


@dataclass(frozen=True)
class EmailRecheckLocation:
    """A fair, metadata-only signal-recheck candidate."""

    id: int
    ledger_id: int
    mailbox: str
    uidvalidity: int
    uid: int


@dataclass
class FeedItem:
    """A unified inbox feed row spanning indexed documents and quarantined ledger rows."""

    ledger_id: int | None
    document_id: uuid.UUID | None
    title: str
    status: str | None
    disposition: str | None
    scores: dict | None
    labels: list[str]
    external_id: str | None
    source_name: str | None
    source_meta: dict | None
    stream_kind: str | None
    origin: str | None
    stream_id: uuid.UUID | None
    stream_title: str | None
    created_at: datetime | None
    decided_by_rule: str | None = None
    archived_at: datetime | None = None
    snoozed_until: datetime | None = None
    resurfaced_at: datetime | None = None
    doc_summary: str | None = None
    url: str | None = None


def _origin_from_meta(source_meta: dict | None) -> str | None:
    """Pick a human-facing origin label out of a document's source_meta."""
    meta = source_meta or {}
    for key in ("from", "original_link", "url", "feed_title"):
        value = meta.get(key)
        if value:
            return str(value)
    return None


@dataclass
class LedgerRow:
    id: int
    stream_id: uuid.UUID
    external_id: str
    disposition: str
    decided_by_rule: str
    labels: list[str]
    scores: dict | None
    document_id: uuid.UUID | None
    message_ref: dict | None
    decided_at: datetime
    reviewed_at: datetime | None
    review_decision: str | None
    stream_title: str | None
    shadow_decision: dict | None = None


@dataclass
class QuarantineQueueRow:
    """A single row in the quarantine queue (list view)."""

    ledger_id: int
    stream_id: uuid.UUID
    stream_title: str | None
    external_id: str
    subject: str | None
    sender: str | None
    scores: dict | None
    labels: list[str]
    decided_by_rule: str
    decided_at: datetime


@dataclass
class QuarantineDetailRow:
    """Full quarantine item detail for the review pane."""

    ledger_id: int
    stream_id: uuid.UUID
    stream_title: str | None
    external_id: str
    subject: str | None
    sender: str | None
    scores: dict | None
    labels: list[str]
    decided_by_rule: str
    decided_at: datetime
    message_preview: str | None
    shadow_decision: dict | None = None


async def get_ledger_entries(
    stream_id: uuid.UUID | None = None,
    disposition: TriageDisposition | None = None,
    limit: int = 50,
) -> list[LedgerRow]:
    """Return ledger rows, optionally filtered by stream and/or disposition."""
    async with async_session() as session:
        stmt = (
            select(StreamTriageLedger, Stream.title)
            .join(Stream, StreamTriageLedger.stream_id == Stream.id)
            .order_by(StreamTriageLedger.decided_at.desc())
            .limit(limit)
        )
        if stream_id is not None:
            stmt = stmt.where(StreamTriageLedger.stream_id == stream_id)
        if disposition is not None:
            stmt = stmt.where(StreamTriageLedger.disposition == disposition)
        result = await session.execute(stmt)
        rows = []
        for ledger, stream_title in result:
            rows.append(
                LedgerRow(
                    id=ledger.id,
                    stream_id=ledger.stream_id,
                    external_id=ledger.external_id,
                    disposition=ledger.disposition.value,
                    decided_by_rule=ledger.decided_by_rule,
                    labels=ledger.labels or [],
                    scores=ledger.scores,
                    document_id=ledger.document_id,
                    message_ref=ledger.message_ref,
                    decided_at=ledger.decided_at,
                    reviewed_at=ledger.reviewed_at,
                    review_decision=ledger.review_decision,
                    stream_title=stream_title,
                    shadow_decision=ledger.shadow_decision,
                )
            )
        return rows


async def get_quarantine_queue(
    stream_id: uuid.UUID | None = None,
    limit: int = 50,
) -> list[QuarantineQueueRow]:
    """Return quarantined ledger rows from ALL streams (no mode filter), newest-first."""
    async with async_session() as session:
        stmt = (
            select(StreamTriageLedger, Stream.title)
            .join(Stream, StreamTriageLedger.stream_id == Stream.id)
            .where(StreamTriageLedger.disposition == TriageDisposition.quarantined)
            .order_by(StreamTriageLedger.decided_at.desc())
            .limit(limit)
        )
        if stream_id is not None:
            stmt = stmt.where(StreamTriageLedger.stream_id == stream_id)
        result = await session.execute(stmt)
        rows = []
        for ledger, stream_title in result:
            ref = ledger.message_ref or {}
            rows.append(
                QuarantineQueueRow(
                    ledger_id=ledger.id,
                    stream_id=ledger.stream_id,
                    stream_title=stream_title,
                    external_id=ledger.external_id,
                    subject=ref.get("subject"),
                    sender=ref.get("from"),
                    scores=ledger.scores,
                    labels=ledger.labels or [],
                    decided_by_rule=ledger.decided_by_rule,
                    decided_at=ledger.decided_at,
                )
            )
        return rows


async def get_quarantine_item(ledger_id: int) -> QuarantineDetailRow | None:
    """Return full detail for a single quarantined ledger row, including message preview."""
    async with async_session() as session:
        stmt = (
            select(StreamTriageLedger, Stream.title)
            .join(Stream, StreamTriageLedger.stream_id == Stream.id)
            .where(StreamTriageLedger.id == ledger_id)
        )
        result = await session.execute(stmt)
        row = result.first()
        if row is None:
            return None
        ledger, stream_title = row
        ref = ledger.message_ref or {}
        # Use retained body preview or fall back to subject/external_id as the preview.
        preview: str | None = ref.get("body") or ref.get("text_body") or ref.get("subject")
        return QuarantineDetailRow(
            ledger_id=ledger.id,
            stream_id=ledger.stream_id,
            stream_title=stream_title,
            external_id=ledger.external_id,
            subject=ref.get("subject"),
            sender=ref.get("from"),
            scores=ledger.scores,
            labels=ledger.labels or [],
            decided_by_rule=ledger.decided_by_rule,
            decided_at=ledger.decided_at,
            message_preview=preview,
            shadow_decision=ledger.shadow_decision,
        )


async def get_inbox_feed(
    segment: str = "all",
    stream_id: uuid.UUID | None = None,
    label: str | None = None,
    limit: int = 50,
) -> list[FeedItem]:
    """Return inbox feed rows for a segment.

    - ``all``: inbox-mode streams, non-archived documents, newest-first.
    - ``archived``: inbox-mode streams, archived documents, newest-archived-first.
    - ``snoozed``: future scheduled Inbox documents, next due first.

    When ``label`` is given only rows whose ledger ``labels`` array contains
    that value are returned.
    """
    from lucid.docs.service import release_due_snoozes

    now = datetime.now(UTC)
    await release_due_snoozes(now)
    async with async_session() as session:
        if segment == "archived":
            visibility = (Document.archived_at.is_not(None),)
            order = (Document.archived_at.desc(), Document.id.desc())
        elif segment == "snoozed":
            visibility = (Document.archived_at.is_(None), Document.snoozed_until.is_not(None))
            order = (Document.snoozed_until.asc(), Document.id.asc())
        else:
            visibility = (Document.archived_at.is_(None), Document.snoozed_until.is_(None))
            order = (
                Document.resurfaced_at.desc().nulls_last(),
                Document.created_at.desc(),
                Document.id.desc(),
            )

        stmt = (
            select(
                Document,
                StreamTriageLedger,
                Stream.title,
                Stream.kind,
                Source.name,
                Summary.summary,
            )
            .join(Stream, Document.stream_id == Stream.id)
            .join(Source, Source.id == Document.source_id)
            .outerjoin(
                StreamTriageLedger,
                StreamTriageLedger.document_id == Document.id,
            )
            .outerjoin(
                Summary, (Summary.document_id == Document.id) & Summary.is_current.is_(True)
            )
            .where(Document.stream_id.isnot(None))
            .where(Stream.mode == StreamMode.inbox)
            .where(*visibility)
            .order_by(*order)
            .limit(limit)
        )
        if stream_id is not None:
            stmt = stmt.where(Document.stream_id == stream_id)
        if label is not None:
            stmt = stmt.where(StreamTriageLedger.labels.contains([label]))
        rows = await session.execute(stmt)
        items = []
        for doc, ledger, stream_title, stream_kind, source_name, doc_summary in rows:
            items.append(
                FeedItem(
                    ledger_id=ledger.id if ledger else None,
                    document_id=doc.id,
                    title=doc.title,
                    status=doc.status.value,
                    disposition=ledger.disposition.value if ledger else None,
                    scores=ledger.scores if ledger else None,
                    labels=(ledger.labels or []) if ledger else [],
                    external_id=doc.external_id,
                    source_name=source_name,
                    source_meta=doc.source_meta or {},
                    url=doc.url,
                    stream_kind=stream_kind.value,
                    origin=_origin_from_meta(doc.source_meta),
                    stream_id=doc.stream_id,
                    stream_title=stream_title,
                    created_at=doc.created_at,
                    decided_by_rule=ledger.decided_by_rule if ledger else None,
                    archived_at=doc.archived_at,
                    snoozed_until=doc.snoozed_until,
                    resurfaced_at=doc.resurfaced_at,
                    doc_summary=doc_summary if doc.status.value == "ready" else None,
                )
            )
        return items


async def reject_quarantined(ledger_id: int, reason_code: str) -> None:
    """Reject a quarantined item under human review.

    Mirrors :func:`admit_quarantined` for the negative case: records the review
    decision and moves the row to the ``rejected`` disposition so it leaves the
    quarantine queue (which filters on ``quarantined``). Does not re-fetch or
    ingest the message. Raises RuntimeError if the ledger row is not found or is
    not quarantined.
    """
    async with async_session() as session:
        row = await session.get(StreamTriageLedger, ledger_id)
        if row is None:
            raise RuntimeError(f"Ledger entry {ledger_id} not found")
        if row.disposition != TriageDisposition.quarantined:
            raise RuntimeError(
                f"Ledger entry {ledger_id} has disposition"
                f" {row.disposition.value!r}, not quarantined"
            )
        await session.execute(
            update(StreamTriageLedger)
            .where(StreamTriageLedger.id == ledger_id)
            .values(
                disposition=TriageDisposition.rejected,
                review_decision="rejected",
                review_reason_code=reason_code,
                reviewed_at=datetime.now(UTC),
            )
        )
        await session.commit()

    log.info("rejected ledger entry %d (reason=%r)", ledger_id, reason_code)


async def unreject_quarantined(ledger_id: int) -> None:
    """Undo a reject: restore a rejected ledger row to the quarantine queue.

    Inverse of :func:`reject_quarantined`. Moves the row back to the
    ``quarantined`` disposition and clears the recorded review decision so it
    reappears in the quarantine queue. Raises RuntimeError if the ledger row is
    not found or is not currently rejected.
    """
    async with async_session() as session:
        row = await session.get(StreamTriageLedger, ledger_id)
        if row is None:
            raise RuntimeError(f"Ledger entry {ledger_id} not found")
        if row.disposition != TriageDisposition.rejected:
            raise RuntimeError(
                f"Ledger entry {ledger_id} has disposition {row.disposition.value!r}, not rejected"
            )
        await session.execute(
            update(StreamTriageLedger)
            .where(StreamTriageLedger.id == ledger_id)
            .values(
                disposition=TriageDisposition.quarantined,
                review_decision=None,
                review_reason_code=None,
                reviewed_at=None,
            )
        )
        await session.commit()

    log.info("un-rejected ledger entry %d (restored to quarantine)", ledger_id)


async def get_email_triage_config(stream_id: uuid.UUID) -> EmailTriageConfig | None:
    """Return the EmailTriageConfig for a stream, or None if not configured."""
    async with async_session() as session:
        result = await session.execute(
            select(EmailTriageConfig).where(EmailTriageConfig.stream_id == stream_id)
        )
        return result.scalar_one_or_none()


async def upsert_email_triage_config(
    stream_id: uuid.UUID,
    allow_senders: list[str] | None = None,
    deny_senders: list[str] | None = None,
    allow_domains: list[str] | None = None,
    deny_domains: list[str] | None = None,
    drop_bulk: bool | None = None,
    run_classifier: bool | None = None,
    promotional_threshold: float | None = None,
) -> EmailTriageConfig:
    """Create or update the triage config for an email stream."""
    async with async_session() as session:
        cfg = await session.get(EmailTriageConfig, stream_id)
        if cfg is None:
            cfg = EmailTriageConfig(
                stream_id=stream_id,
                allow_senders=allow_senders or [],
                deny_senders=deny_senders or [],
                allow_domains=allow_domains or [],
                deny_domains=deny_domains or [],
                drop_bulk=drop_bulk if drop_bulk is not None else True,
                run_classifier=run_classifier if run_classifier is not None else True,
                promotional_threshold=(
                    promotional_threshold if promotional_threshold is not None else 0.6
                ),
            )
            session.add(cfg)
        else:
            if allow_senders is not None:
                cfg.allow_senders = allow_senders
            if deny_senders is not None:
                cfg.deny_senders = deny_senders
            if allow_domains is not None:
                cfg.allow_domains = allow_domains
            if deny_domains is not None:
                cfg.deny_domains = deny_domains
            if drop_bulk is not None:
                cfg.drop_bulk = drop_bulk
            if run_classifier is not None:
                cfg.run_classifier = run_classifier
            if promotional_threshold is not None:
                cfg.promotional_threshold = promotional_threshold
        await session.commit()
        await session.refresh(cfg)
        return cfg


async def _refresh_selective_signal(session, ledger: StreamTriageLedger) -> None:
    """Re-evaluate the one supported capture signal across live locations."""
    from lucid.ingest.streams.email_capture import flag_signal_snapshot

    # Capture intent is monotonic. Once pending (or terminal), later location
    # changes may update locator state but must not erase the matched decision.
    if ledger.disposition != TriageDisposition.skipped:
        return

    locations = list(
        (
            await session.execute(
                select(EmailMessageLocation).where(
                    EmailMessageLocation.ledger_id == ledger.id,
                    EmailMessageLocation.present.is_(True),
                )
            )
        ).scalars()
    )
    matched = any(flag_signal_snapshot(location.flags)["matched"] for location in locations)
    now = datetime.now(UTC)
    ledger.signal_snapshot = {"matched": matched, "flag": "\\Flagged"}
    ledger.last_signal_checked_at = now
    if matched and ledger.disposition == TriageDisposition.skipped:
        ledger.disposition = TriageDisposition.pending
        ledger.signal_matched_at = now
        ledger.next_capture_retry_at = now


async def upsert_email_metadata(stream_id: uuid.UUID, record) -> int:
    """Atomically persist one metadata-only observation and its signal decision.

    This intentionally stores no subject, sender, message body, or attachment data.
    A Message-ID may own multiple locations; any present ``\\Flagged`` location
    moves its single ledger row from ``skipped`` to ``pending``.
    """
    from lucid.ingest.streams.email_capture import flag_signal_snapshot

    now = datetime.now(UTC)
    async with async_session() as session:
        # The public poller already serializes per stream, but this helper is also
        # used by force-poll/recovery paths. A separate two-int advisory namespace
        # closes the absent-row race that SELECT FOR UPDATE alone cannot lock.
        await session.execute(
            text("SELECT pg_advisory_xact_lock(:namespace, hashtext(:stream_key))"),
            {"namespace": 0x48454D, "stream_key": str(stream_id)},
        )
        ledger = (
            await session.execute(
                select(StreamTriageLedger)
                .where(
                    StreamTriageLedger.stream_id == stream_id,
                    StreamTriageLedger.external_id == record.external_id,
                )
                .with_for_update()
            )
        ).scalar_one_or_none()
        if ledger is None:
            matched = bool(flag_signal_snapshot(record.flags)["matched"])
            ledger = StreamTriageLedger(
                stream_id=stream_id,
                external_id=record.external_id,
                disposition=(TriageDisposition.pending if matched else TriageDisposition.skipped),
                decided_by_rule="imap-flagged",
                policy_version="1",
                signal_snapshot={"matched": matched, "flag": "\\Flagged"},
                last_signal_checked_at=now,
                signal_matched_at=now if matched else None,
                next_capture_retry_at=now if matched else None,
            )
            session.add(ledger)
            await session.flush()
        elif ledger.disposition not in {
            TriageDisposition.skipped,
            TriageDisposition.pending,
        }:
            # Historical all-mail decisions and already-indexed messages are
            # terminal. Selective discovery must not reinterpret or decorate them.
            return ledger.id

        location = (
            await session.execute(
                select(EmailMessageLocation)
                .where(
                    EmailMessageLocation.stream_id == stream_id,
                    EmailMessageLocation.mailbox == record.mailbox,
                    EmailMessageLocation.uidvalidity == record.uidvalidity,
                    EmailMessageLocation.uid == record.uid,
                )
                .with_for_update()
            )
        ).scalar_one_or_none()
        if location is None:
            location = EmailMessageLocation(
                ledger_id=ledger.id,
                stream_id=stream_id,
                mailbox=record.mailbox,
                uidvalidity=record.uidvalidity,
                uid=record.uid,
                flags=list(record.flags),
                present=True,
                last_seen_at=now,
                last_checked_at=now,
            )
            session.add(location)
        elif location.ledger_id != ledger.id:
            raise RuntimeError(
                "IMAP location identity is already attached to a different ledger row"
            )
        else:
            location.flags = list(record.flags)
            location.present = True
            location.last_seen_at = now
            location.last_checked_at = now

        await session.flush()
        await _refresh_selective_signal(session, ledger)
        await session.commit()
        return ledger.id


async def select_skipped_email_locations(
    stream_id: uuid.UUID, *, limit: int
) -> list[EmailRecheckLocation]:
    """Return the oldest present skipped locations for a fair flags-only refresh."""
    async with async_session() as session:
        rows = await session.execute(
            select(EmailMessageLocation)
            .join(StreamTriageLedger, StreamTriageLedger.id == EmailMessageLocation.ledger_id)
            .where(
                EmailMessageLocation.stream_id == stream_id,
                EmailMessageLocation.present.is_(True),
                StreamTriageLedger.disposition == TriageDisposition.skipped,
            )
            .order_by(EmailMessageLocation.last_checked_at, EmailMessageLocation.id)
            .limit(limit)
        )
        return [
            EmailRecheckLocation(
                id=row.id,
                ledger_id=row.ledger_id,
                mailbox=row.mailbox,
                uidvalidity=row.uidvalidity,
                uid=row.uid,
            )
            for row in rows.scalars()
        ]


async def record_email_location_recheck(location_id: int, flags: tuple[str, ...] | None) -> None:
    """Record a flags-only result, or mark a missing UID no longer present."""
    now = datetime.now(UTC)
    async with async_session() as session:
        ledger_id = await session.scalar(
            select(EmailMessageLocation.ledger_id).where(EmailMessageLocation.id == location_id)
        )
        if ledger_id is None:
            return
        # Keep the global lock order ledger -> location, matching metadata upserts
        # and capture claims, so force-poll races cannot deadlock each other.
        ledger = await session.get(StreamTriageLedger, ledger_id, with_for_update=True)
        location = (
            await session.execute(
                select(EmailMessageLocation)
                .where(
                    EmailMessageLocation.id == location_id,
                    EmailMessageLocation.ledger_id == ledger_id,
                )
                .with_for_update()
            )
        ).scalar_one_or_none()
        if location is None:
            return
        location.last_checked_at = now
        if flags is None:
            location.present = False
        else:
            location.present = True
            location.flags = list(flags)
            location.last_seen_at = now
        if ledger is not None:
            await _refresh_selective_signal(session, ledger)
        await session.commit()


async def mark_stale_email_locations(
    stream_id: uuid.UUID,
    mailbox: str,
    current_uidvalidity: int,
) -> int:
    """Retire locations from older UID namespaces after a mailbox reset."""
    now = datetime.now(UTC)
    async with async_session() as session:
        ledger_ids = sorted(
            set(
                (
                    await session.execute(
                        select(EmailMessageLocation.ledger_id).where(
                            EmailMessageLocation.stream_id == stream_id,
                            EmailMessageLocation.mailbox == mailbox,
                            EmailMessageLocation.uidvalidity != current_uidvalidity,
                            EmailMessageLocation.present.is_(True),
                        )
                    )
                ).scalars()
            )
        )
        if not ledger_ids:
            return 0

        ledgers = list(
            (
                await session.execute(
                    select(StreamTriageLedger)
                    .where(StreamTriageLedger.id.in_(ledger_ids))
                    .order_by(StreamTriageLedger.id)
                    .with_for_update()
                )
            ).scalars()
        )
        result = await session.execute(
            update(EmailMessageLocation)
            .where(
                EmailMessageLocation.stream_id == stream_id,
                EmailMessageLocation.mailbox == mailbox,
                EmailMessageLocation.uidvalidity != current_uidvalidity,
                EmailMessageLocation.present.is_(True),
            )
            .values(present=False, last_checked_at=now)
        )
        for ledger in ledgers:
            await _refresh_selective_signal(session, ledger)
        await session.commit()
        return int(result.rowcount or 0)


async def claim_pending_email_captures(
    stream_id: uuid.UUID, *, limit: int
) -> list[EmailCaptureClaim]:
    """Claim due pending rows and select a present mailbox locator for each."""
    now = datetime.now(UTC)
    claims: list[EmailCaptureClaim] = []
    async with async_session() as session:
        has_present_location = (
            select(EmailMessageLocation.id)
            .where(
                EmailMessageLocation.ledger_id == StreamTriageLedger.id,
                EmailMessageLocation.present.is_(True),
            )
            .exists()
        )
        ledgers = list(
            (
                await session.execute(
                    select(StreamTriageLedger)
                    .where(
                        StreamTriageLedger.stream_id == stream_id,
                        StreamTriageLedger.disposition == TriageDisposition.pending,
                        (StreamTriageLedger.next_capture_retry_at.is_(None))
                        | (StreamTriageLedger.next_capture_retry_at <= now),
                        has_present_location,
                    )
                    .order_by(
                        StreamTriageLedger.next_capture_retry_at,
                        StreamTriageLedger.signal_matched_at,
                        StreamTriageLedger.id,
                    )
                    .limit(limit)
                    .with_for_update(skip_locked=True)
                )
            ).scalars()
        )
        for ledger in ledgers:
            locations = list(
                (
                    await session.execute(
                        select(EmailMessageLocation)
                        .where(
                            EmailMessageLocation.ledger_id == ledger.id,
                            EmailMessageLocation.present.is_(True),
                        )
                        .order_by(EmailMessageLocation.id)
                    )
                ).scalars()
            )
            if not locations:
                continue
            location = next(
                (
                    candidate
                    for candidate in locations
                    if "\\flagged" in {flag.casefold() for flag in candidate.flags}
                ),
                locations[0],
            )
            ledger.capture_attempts += 1
            # Reserve this item briefly, preventing a duplicate claim if another
            # caller starts after the transaction commits but before body capture.
            ledger.next_capture_retry_at = now + timedelta(minutes=5)
            claims.append(
                EmailCaptureClaim(
                    ledger_id=ledger.id,
                    stream_id=ledger.stream_id,
                    external_id=ledger.external_id,
                    mailbox=location.mailbox,
                    uidvalidity=location.uidvalidity,
                    uid=location.uid,
                )
            )
        await session.commit()
    return claims


async def complete_pending_email_capture(ledger_id: int, document_id: uuid.UUID) -> None:
    """Finish a claimed capture only after the document exists."""
    async with async_session() as session:
        ledger = await session.get(StreamTriageLedger, ledger_id, with_for_update=True)
        if ledger is None:
            raise RuntimeError(f"Ledger entry {ledger_id} not found")
        if ledger.disposition == TriageDisposition.indexed and ledger.document_id == document_id:
            return
        if ledger.disposition != TriageDisposition.pending:
            raise RuntimeError(
                f"Ledger entry {ledger_id} is not pending (found {ledger.disposition.value!r})"
            )
        ledger.disposition = TriageDisposition.indexed
        ledger.document_id = document_id
        ledger.last_ingested_at = datetime.now(UTC)
        ledger.capture_last_error = None
        ledger.next_capture_retry_at = None
        await session.commit()


async def fail_pending_email_capture(ledger_id: int, error: str) -> None:
    """Leave a failed body capture pending with bounded exponential backoff."""
    from lucid.streams.service import _sanitize_error

    async with async_session() as session:
        ledger = await session.get(StreamTriageLedger, ledger_id, with_for_update=True)
        if ledger is None or ledger.disposition != TriageDisposition.pending:
            return
        attempt = max(1, ledger.capture_attempts)
        base_delay = min(2 ** min(attempt, 17), 24 * 60 * 60)
        # Deterministic jitter keeps tests stable while ensuring many failures do
        # not synchronize onto the same retry second after an outage.
        jitter = 0.8 + ((ledger.id * 37 + attempt * 17) % 401) / 1000
        delay_seconds = min(24 * 60 * 60, max(1, round(base_delay * jitter)))
        ledger.capture_last_error = _sanitize_error(error)
        ledger.next_capture_retry_at = datetime.now(UTC) + timedelta(seconds=delay_seconds)
        await session.commit()


async def write_ledger_entry(
    stream_id: uuid.UUID,
    external_id: str,
    disposition: TriageDisposition,
    decided_by_rule: str,
    policy_version: str,
    scores: TriageScores | None = None,
    labels: list[str] | None = None,
    classifier_version: str | None = None,
    document_id: uuid.UUID | None = None,
    message_ref: dict | None = None,
    source_version: str | None = None,
    content_hash: str | None = None,
    shadow_decision: dict | None | object = _SHADOW_UNSET,
) -> int:
    """Insert or update a ledger row and return its id.

    For mutable-item streams an existing row is updated in place so the
    (stream_id, external_id) pair stays unique.
    Omit shadow_decision to retain its last report on unrelated updates. Pass a
    report to replace it or explicit None to clear a deliberately rerun decision.
    """
    from datetime import datetime

    async with async_session() as session:
        result = await session.execute(
            select(StreamTriageLedger).where(
                StreamTriageLedger.stream_id == stream_id,
                StreamTriageLedger.external_id == external_id,
            )
        )
        row = result.scalar_one_or_none()

        if row is not None:
            row.disposition = disposition
            row.decided_by_rule = decided_by_rule
            row.scores = scores.to_dict() if scores else (row.scores if row.scores else None)
            row.labels = labels if labels is not None else row.labels
            row.classifier_version = classifier_version or row.classifier_version
            if document_id is not None:
                row.document_id = document_id
            row.message_ref = message_ref if message_ref is not None else row.message_ref
            row.source_version = source_version or row.source_version
            row.content_hash = content_hash or row.content_hash
            if shadow_decision is not _SHADOW_UNSET:
                row.shadow_decision = cast(dict | None, shadow_decision)
            if document_id is not None:
                row.last_ingested_at = datetime.now(UTC)
            await session.commit()
            return row.id

        row = StreamTriageLedger(
            stream_id=stream_id,
            external_id=external_id,
            disposition=disposition,
            scores=scores.to_dict() if scores else None,
            labels=labels or [],
            decided_by_rule=decided_by_rule,
            classifier_version=classifier_version,
            policy_version=policy_version,
            document_id=document_id,
            message_ref=message_ref,
            source_version=source_version,
            content_hash=content_hash,
            shadow_decision=(
                None if shadow_decision is _SHADOW_UNSET else cast(dict | None, shadow_decision)
            ),
            last_ingested_at=datetime.now(UTC) if document_id is not None else None,
        )
        session.add(row)
        await session.commit()
        return row.id


async def update_ledger_document_id(ledger_id: int, document_id: uuid.UUID) -> None:
    """Set document_id on a ledger row after successful ingestion."""
    async with async_session() as session:
        await session.execute(
            update(StreamTriageLedger)
            .where(StreamTriageLedger.id == ledger_id)
            .values(document_id=document_id, last_ingested_at=datetime.now(UTC))
        )
        await session.commit()


async def ledger_entry_exists(stream_id: uuid.UUID, external_id: str) -> bool:
    """Return True if a ledger entry already exists for this (stream, external_id) pair."""
    async with async_session() as session:
        result = await session.execute(
            select(StreamTriageLedger.id).where(
                StreamTriageLedger.stream_id == stream_id,
                StreamTriageLedger.external_id == external_id,
            )
        )
        return result.scalar_one_or_none() is not None


async def document_id_for_stream_item(stream_id: uuid.UUID, external_id: str) -> uuid.UUID | None:
    """Return document_id for an already-ingested stream item, or None."""
    async with async_session() as session:
        result = await session.execute(
            select(Document.id).where(
                Document.stream_id == stream_id,
                Document.external_id == external_id,
            )
        )
        return result.scalar_one_or_none()


async def admit_quarantined(ledger_id: int) -> uuid.UUID:
    """Admit a quarantined item using its provider-safe retained payload.

    Returns the document_id of the newly ingested document.
    Raises RuntimeError if the ledger row is not found or not quarantined.
    """
    from lucid.ingest.streams.imap import (
        acquire_email_message,
        connect_imap,
    )
    from lucid.streams.service import ingest_stream_item, resolve_stream_secret

    async with async_session() as session:
        row = await session.get(StreamTriageLedger, ledger_id)
        if row is None:
            raise RuntimeError(f"Ledger entry {ledger_id} not found")
        if row.disposition != TriageDisposition.quarantined:
            raise RuntimeError(
                f"Ledger entry {ledger_id} has disposition"
                f" {row.disposition.value!r}, not quarantined"
            )
        stream = await session.get(Stream, row.stream_id)
        if stream is None:
            raise RuntimeError(f"Stream {row.stream_id} not found")

        stream_id = row.stream_id
        external_id = row.external_id
        message_ref = row.message_ref or {}

    if stream.kind == StreamKind.slack:
        from lucid.ingest.acquire import AcquiredContent
        from lucid.streams.service import upsert_stream_item

        summary = str(message_ref.get("summary") or "").strip()
        title = str(message_ref.get("title") or "Slack conversation").strip()
        if not summary:
            raise RuntimeError(f"Ledger entry {ledger_id} has no retained Slack summary")
        slack_meta = {
            key: value
            for key, value in message_ref.items()
            if key in {"team_id", "channel_id", "root_ts", "reply_count"}
        }
        acquired = AcquiredContent(
            raw_bytes=(f"# {title}\n\n## Summary\n\n{summary}\n").encode(),
            content_type="text/markdown",
            title=title,
            meta={"slack": {"schema_version": 1, **slack_meta}},
        )
        doc_id = await upsert_stream_item(acquired, "slack", stream_id, external_id)
        async with async_session() as session:
            await session.execute(
                update(StreamTriageLedger)
                .where(StreamTriageLedger.id == ledger_id)
                .values(
                    disposition=TriageDisposition.indexed,
                    document_id=doc_id,
                    reviewed_at=datetime.now(UTC),
                    review_decision="admitted",
                )
            )
            await session.commit()
        return doc_id

    retained_rfc822 = message_ref.get("raw_rfc822_b64")
    if retained_rfc822:
        try:
            raw_rfc822 = base64.b64decode(retained_rfc822, validate=True)
        except (ValueError, TypeError) as exc:
            raise RuntimeError(
                f"Ledger entry {ledger_id} has invalid retained RFC822 content"
            ) from exc
        acquired = await acquire_email_message(
            raw_rfc822,
            stream_id,
            int(message_ref.get("uid", 0)),
            int(message_ref.get("uidvalidity", 0)),
        )
    else:
        message_id_header = message_ref.get("message_id", "")
        mailbox = message_ref.get("mailbox", "INBOX")

        if not message_id_header:
            raise RuntimeError(
                f"Ledger entry {ledger_id} has no message_ref.message_id"
                " — cannot re-fetch from IMAP"
            )

        config = stream.config or {}
        password = await resolve_stream_secret(stream, legacy_account=config.get("username", ""))
        if not password:
            raise RuntimeError(f"No stored IMAP password found for stream {stream_id}")

        conn = await connect_imap(config, password)
        try:
            await conn.select(mailbox)
            search_resp = await conn.uid("SEARCH", f'HEADER Message-Id "{message_id_header}"')
            if search_resp.result != "OK":
                raise RuntimeError(f"IMAP SEARCH failed for Message-ID {message_id_header!r}")

            uid_bytes = b" ".join(
                line for line in search_resp.lines if isinstance(line, (bytes, bytearray))
            )
            uids = [int(u) for u in uid_bytes.split() if u.isdigit()]
            if not uids:
                raise RuntimeError(
                    f"Message {message_id_header!r} not found in mailbox {mailbox!r}"
                    " — may have been deleted"
                )

            uid = uids[0]
            fetch_resp = await conn.uid("FETCH", str(uid), "(UID INTERNALDATE BODY.PEEK[])")
            if fetch_resp.result != "OK" or len(fetch_resp.lines) < 2:
                raise RuntimeError(f"IMAP FETCH failed for uid={uid}")

            raw_rfc822 = bytes(fetch_resp.lines[1])
            uidvalidity = message_ref.get("uidvalidity", 0)
            acquired = await acquire_email_message(raw_rfc822, stream_id, uid, uidvalidity)
            from lucid.ingest.streams.imap import receipt_metadata

            acquired.meta.update(receipt_metadata(fetch_resp.lines, int(uid)))
        finally:
            with contextlib.suppress(Exception):
                await conn.logout()

    doc_id = await ingest_stream_item(acquired, "email", stream_id, external_id)

    async with async_session() as session:
        await session.execute(
            update(StreamTriageLedger)
            .where(StreamTriageLedger.id == ledger_id)
            .values(
                disposition=TriageDisposition.indexed,
                document_id=doc_id,
                reviewed_at=datetime.now(UTC),
                review_decision="admitted",
            )
        )
        await session.commit()

    log.info("admitted ledger entry %d → document %s", ledger_id, doc_id)
    return doc_id

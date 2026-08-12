"""Triage service — ledger queries and quarantine admit flow."""

from __future__ import annotations

import base64
import contextlib
import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy import select, update

if TYPE_CHECKING:
    from hermione.ingest.streams.triage import TriageScores

from hermione.db import async_session
from hermione.models.knowledge import (
    Document,
    EmailTriageConfig,
    Source,
    Stream,
    StreamMode,
    StreamTriageLedger,
    Summary,
    TriageDisposition,
)

log = logging.getLogger(__name__)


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

    When ``label`` is given only rows whose ledger ``labels`` array contains
    that value are returned.
    """
    async with async_session() as session:
        archived_filter = (
            Document.archived_at.isnot(None)
            if segment == "archived"
            else Document.archived_at.is_(None)
        )
        order = (
            Document.archived_at.desc() if segment == "archived" else Document.created_at.desc()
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
            .outerjoin(Summary, Summary.document_id == Document.id)
            .where(Document.stream_id.isnot(None))
            .where(Stream.mode == StreamMode.inbox)
            .where(archived_filter)
            .order_by(order)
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
                    doc_summary=doc_summary,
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
                f"Ledger entry {ledger_id} has disposition"
                f" {row.disposition.value!r}, not rejected"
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
) -> int:
    """Insert or update a ledger row and return its id.

    For mutable-item streams an existing row is updated in place so the
    (stream_id, external_id) pair stays unique.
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
    """Admit a quarantined item: fetch from IMAP, run ingest, update ledger.

    Returns the document_id of the newly ingested document.
    Raises RuntimeError if the ledger row is not found or not quarantined.
    """
    from hermione.ingest.streams.imap import (
        acquire_email_message,
        connect_imap,
    )
    from hermione.streams.service import ingest_stream_item, resolve_stream_secret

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
            fetch_resp = await conn.uid("FETCH", str(uid), "(RFC822 UID)")
            if fetch_resp.result != "OK" or len(fetch_resp.lines) < 2:
                raise RuntimeError(f"IMAP FETCH failed for uid={uid}")

            raw_rfc822 = bytes(fetch_resp.lines[1])
            uidvalidity = message_ref.get("uidvalidity", 0)
            acquired = await acquire_email_message(raw_rfc822, stream_id, uid, uidvalidity)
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

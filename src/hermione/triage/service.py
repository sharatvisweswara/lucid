"""Triage service — ledger queries and quarantine admit flow."""

from __future__ import annotations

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
    Stream,
    StreamTriageLedger,
    TriageDisposition,
)

log = logging.getLogger(__name__)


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
) -> int:
    """Insert a new ledger row and return its id."""
    async with async_session() as session:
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
            .values(document_id=document_id)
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


async def document_id_for_stream_item(
    stream_id: uuid.UUID, external_id: str
) -> uuid.UUID | None:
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
    import keyring  # noqa: PLC0415

    from hermione.ingest.streams.imap import (
        acquire_email_message,
        connect_imap,
    )
    from hermione.streams.service import ingest_stream_item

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

    message_id_header = message_ref.get("message_id", "")
    mailbox = message_ref.get("mailbox", "INBOX")

    if not message_id_header:
        raise RuntimeError(
            f"Ledger entry {ledger_id} has no message_ref.message_id — cannot re-fetch from IMAP"
        )

    config = stream.config or {}
    secret_ref = config.get("secret_ref", "")
    if not secret_ref:
        raise RuntimeError(f"Stream {stream_id} has no secret_ref in config")

    password = keyring.get_password(secret_ref, config.get("username", ""))
    if not password:
        raise RuntimeError(f"No IMAP password found in keyring for stream {stream_id}")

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

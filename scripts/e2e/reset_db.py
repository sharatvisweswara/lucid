"""Reset and seed the deterministic e2e database."""

from __future__ import annotations

import argparse
import asyncio
import base64
import os
import re
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

SAFE_DATABASE_NAME = re.compile(r"^[A-Za-z0-9_]+$")
E2E_DATABASE_NAME = "hermione_e2e"


def _database_url() -> str:
    raw = os.environ.get("DATABASE_URL")
    if not raw:
        raise RuntimeError("DATABASE_URL is required for e2e reset/seed operations.")
    return raw


def _validate_database_name(database_url: str) -> str:
    database = make_url(database_url).database
    if not database or not SAFE_DATABASE_NAME.fullmatch(database):
        raise RuntimeError(
            "DATABASE_URL must point at a simple named Postgres database, "
            f"got {database!r}."
        )
    if database != E2E_DATABASE_NAME:
        raise RuntimeError(
            f"DATABASE_URL must point at the disposable {E2E_DATABASE_NAME!r} database, "
            f"got {database!r}."
        )
    return database


async def _with_retry(fn: Callable[[], Awaitable[None]], *, attempts: int = 30) -> None:
    for attempt in range(1, attempts + 1):
        try:
            await fn()
            return
        except Exception:
            if attempt == attempts:
                raise
            await asyncio.sleep(1)


async def reset_database() -> None:
    database_url = _database_url()
    database_name = _validate_database_name(database_url)
    admin_url = make_url(database_url).set(database="postgres").render_as_string(
        hide_password=False
    )
    engine = create_async_engine(admin_url, isolation_level="AUTOCOMMIT")

    async def _reset() -> None:
        async with engine.connect() as conn:
            await conn.execute(
                text(
                    """
                    select pg_terminate_backend(pid)
                    from pg_stat_activity
                    where datname = :database_name
                      and pid <> pg_backend_pid()
                    """
                ),
                {"database_name": database_name},
            )
            await conn.execute(text(f'drop database if exists "{database_name}"'))
            await conn.execute(text(f'create database "{database_name}"'))

    try:
        await _with_retry(_reset)
    finally:
        await engine.dispose()


async def seed_database() -> None:
    from hermione.db import async_session
    from hermione.models.knowledge import (
        Document,
        DocumentEntity,
        DocumentStatus,
        EmailMessageLocation,
        Entity,
        Source,
        Stream,
        StreamKind,
        StreamMode,
        StreamTriageLedger,
        Summary,
        TriageDisposition,
    )

    async with async_session() as session:
        retained_admission_message = base64.b64encode(
            b"From: briefing@apollo.test\r\n"
            b"To: ada@apollo.test\r\n"
            b"Message-ID: <seeded-quarantine-apollo-admit@e2e.local>\r\n"
            b"Subject: Apollo Project retained launch brief\r\n"
            b"Date: Thu, 01 Jan 2026 12:00:00 +0000\r\n"
            b"Content-Type: text/plain; charset=utf-8\r\n"
            b"\r\n"
            b"The retained Apollo Project launch brief is ready for Ada Lovelace to review.\r\n"
        ).decode("ascii")
        source = (
            await session.execute(select(Source).where(Source.name == "email"))
        ).scalar_one_or_none()
        if source is None:
            source = Source(name="email")
            session.add(source)
            await session.flush()

        file_source = (
            await session.execute(select(Source).where(Source.name == "file"))
        ).scalar_one_or_none()
        if file_source is None:
            file_source = Source(name="file")
            session.add(file_source)
            await session.flush()

        canonical_entity = (
            await session.execute(
                select(Entity).where(
                    Entity.name == "Hermione E2E Canonical Lab",
                    Entity.entity_type == "organization",
                    Entity.canonical_entity_id.is_(None),
                    Entity.retired_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if canonical_entity is None:
            canonical_entity = Entity(
                name="Hermione E2E Canonical Lab",
                entity_type="organization",
                description="Canonical destination for deterministic entity-curation coverage.",
            )
            session.add(canonical_entity)
            await session.flush()

        duplicate_entity = (
            await session.execute(
                select(Entity).where(
                    Entity.name == "Hermione E2E Legacy Lab",
                    Entity.entity_type == "organization",
                    Entity.canonical_entity_id.is_(None),
                    Entity.retired_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if duplicate_entity is None:
            duplicate_entity = Entity(
                name="Hermione E2E Legacy Lab",
                entity_type="organization",
                description="Same-type duplicate used by the deterministic merge flow.",
            )
            session.add(duplicate_entity)
            await session.flush()

        entity_documents = [
            (
                "seeded-entity-merge-canonical",
                "Entity Merge Canonical Evidence",
                [(canonical_entity.id, 1)],
            ),
            (
                "seeded-entity-merge-legacy",
                "Entity Merge Legacy Evidence",
                [(duplicate_entity.id, 1)],
            ),
            (
                "seeded-entity-merge-overlap",
                "Entity Merge Overlap Evidence",
                [(canonical_entity.id, 3), (duplicate_entity.id, 2)],
            ),
        ]
        for external_id, title, entity_mentions in entity_documents:
            entity_document = (
                await session.execute(select(Document).where(Document.external_id == external_id))
            ).scalar_one_or_none()
            if entity_document is None:
                entity_document = Document(
                    title=title,
                    content_type="text/plain",
                    normalized_content=(
                        f"{title} keeps deterministic evidence for the entity merge test."
                    ),
                    status=DocumentStatus.ready,
                    source_id=file_source.id,
                    source_meta={"filename": f"{external_id}.txt"},
                    external_id=external_id,
                )
                session.add(entity_document)
                await session.flush()
            for entity_id, mention_count in entity_mentions:
                association = (
                    await session.execute(
                        select(DocumentEntity).where(
                            DocumentEntity.document_id == entity_document.id,
                            DocumentEntity.entity_id == entity_id,
                        )
                    )
                ).scalar_one_or_none()
                if association is None:
                    session.add(
                        DocumentEntity(
                            document_id=entity_document.id,
                            entity_id=entity_id,
                            mention_count=mention_count,
                        )
                    )

        stream = (
            await session.execute(
                select(Stream).where(Stream.kind == StreamKind.email, Stream.url == "imap://e2e.local")
            )
        ).scalar_one_or_none()
        if stream is None:
            stream = Stream(
                kind=StreamKind.email,
                mode=StreamMode.inbox,
                url="imap://e2e.local",
                title="Launch Mailbox",
                # This stream exists to exercise safe status/edit UI, not a live
                # mailbox. Keep the worker from turning fixture setup into an
                # expected authentication failure during the deterministic run.
                enabled=False,
                config={
                    "host": "imap.seeded.e2e.test",
                    "port": 993,
                    "username": "ada@apollo.test",
                    "mailboxes": ["INBOX"],
                    "email_capture": {"strategy": "starred", "initial_backfill_count": 20},
                },
            )
            session.add(stream)
            await session.flush()

        selective_backlog = (
            await session.execute(
                select(StreamTriageLedger).where(
                    StreamTriageLedger.stream_id == stream.id,
                    StreamTriageLedger.external_id == "<seeded-selective-backlog@e2e.local>",
                )
            )
        ).scalar_one_or_none()
        now = datetime.now(UTC)
        if selective_backlog is None:
            selective_backlog = StreamTriageLedger(
                stream_id=stream.id,
                external_id="<seeded-selective-backlog@e2e.local>",
                disposition=TriageDisposition.skipped,
                decided_by_rule="imap-flagged",
                policy_version="1",
                signal_snapshot={"matched": False, "flag": "\\Flagged"},
                last_signal_checked_at=now,
            )
            session.add(selective_backlog)
            await session.flush()

        selective_location = (
            await session.execute(
                select(EmailMessageLocation).where(
                    EmailMessageLocation.stream_id == stream.id,
                    EmailMessageLocation.mailbox == "INBOX",
                    EmailMessageLocation.uidvalidity == 1,
                    EmailMessageLocation.uid == 9001,
                )
            )
        ).scalar_one_or_none()
        if selective_location is None:
            session.add(
                EmailMessageLocation(
                    ledger_id=selective_backlog.id,
                    stream_id=stream.id,
                    mailbox="INBOX",
                    uidvalidity=1,
                    uid=9001,
                    flags=["\\Seen"],
                    last_seen_at=now,
                    last_checked_at=now,
                )
            )

        seeded_doc = (
            await session.execute(
                select(Document).where(Document.external_id == "seeded-inbox-apollo-status")
            )
        ).scalar_one_or_none()
        if seeded_doc is None:
            seeded_doc = Document(
                title="Apollo Project Inbox Status",
                content_type="text/plain",
                normalized_content=(
                    "Apollo Project launch updates stay in Hermione so Ada Lovelace can "
                    "review one clean status trail before handoff."
                ),
                status=DocumentStatus.ready,
                source_id=source.id,
                source_meta={
                    "from": "ops@apollo.test",
                    "subject": "Apollo Project inbox status",
                },
                stream_id=stream.id,
                external_id="seeded-inbox-apollo-status",
            )
            session.add(seeded_doc)
            await session.flush()
            session.add(
                Summary(
                    document_id=seeded_doc.id,
                    summary="Apollo Project launch status is staged in Hermione for Ada Lovelace.",
                    abstract=(
                        "Apollo Project launch status is staged in Hermione so the inbox has "
                        "one deterministic stream-backed row for e2e coverage."
                    ),
                )
            )

        indexed_ledger = (
            await session.execute(
                select(StreamTriageLedger).where(
                    StreamTriageLedger.stream_id == stream.id,
                    StreamTriageLedger.external_id == "seeded-inbox-apollo-status",
                )
            )
        ).scalar_one_or_none()
        if indexed_ledger is None:
            session.add(
                StreamTriageLedger(
                    stream_id=stream.id,
                    external_id="seeded-inbox-apollo-status",
                    disposition=TriageDisposition.indexed,
                    labels=["urgent"],
                    scores={"urgent": 0.88, "needs-reply": 0.12},
                    decided_by_rule="seeded:e2e:indexed",
                    policy_version="e2e-v1",
                    document_id=seeded_doc.id,
                    message_ref={
                        "subject": "Apollo Project inbox status",
                        "from": "ops@apollo.test",
                        "body": (
                            "Hermione preserved the Apollo Project launch status for Ada Lovelace."
                        ),
                    },
                )
            )

        second_seeded_doc = (
            await session.execute(
                select(Document).where(Document.external_id == "seeded-inbox-apollo-decisions")
            )
        ).scalar_one_or_none()
        if second_seeded_doc is None:
            second_seeded_doc = Document(
                title="Apollo Project Inbox Decisions",
                content_type="text/plain",
                normalized_content=(
                    "Apollo Project launch decisions are ready for Ada Lovelace to review "
                    "alongside the status update before handoff."
                ),
                status=DocumentStatus.ready,
                source_id=source.id,
                source_meta={
                    "from": "decisions@apollo.test",
                    "subject": "Apollo Project inbox decisions",
                },
                stream_id=stream.id,
                external_id="seeded-inbox-apollo-decisions",
            )
            session.add(second_seeded_doc)
            await session.flush()
            session.add(
                Summary(
                    document_id=second_seeded_doc.id,
                    summary="Apollo Project launch decisions are ready for review.",
                    abstract=(
                        "Apollo Project launch decisions provide a second deterministic "
                        "inbox row for the bulk-action e2e flow."
                    ),
                )
            )

        second_indexed_ledger = (
            await session.execute(
                select(StreamTriageLedger).where(
                    StreamTriageLedger.stream_id == stream.id,
                    StreamTriageLedger.external_id == "seeded-inbox-apollo-decisions",
                )
            )
        ).scalar_one_or_none()
        if second_indexed_ledger is None:
            session.add(
                StreamTriageLedger(
                    stream_id=stream.id,
                    external_id="seeded-inbox-apollo-decisions",
                    disposition=TriageDisposition.indexed,
                    labels=["needs-reply"],
                    scores={"needs-reply": 0.91, "urgent": 0.09},
                    decided_by_rule="seeded:e2e:indexed",
                    policy_version="e2e-v1",
                    document_id=second_seeded_doc.id,
                    message_ref={
                        "subject": "Apollo Project inbox decisions",
                        "from": "decisions@apollo.test",
                        "body": (
                            "Hermione preserved the Apollo Project launch decisions for "
                            "Ada Lovelace."
                        ),
                    },
                )
            )

        admitted_quarantine = (
            await session.execute(
                select(StreamTriageLedger).where(
                    StreamTriageLedger.stream_id == stream.id,
                    StreamTriageLedger.external_id == "seeded-quarantine-apollo-admit",
                )
            )
        ).scalar_one_or_none()
        if admitted_quarantine is None:
            session.add(
                StreamTriageLedger(
                    stream_id=stream.id,
                    external_id="seeded-quarantine-apollo-admit",
                    disposition=TriageDisposition.quarantined,
                    labels=["informational", "urgent"],
                    scores={"informational": 0.72, "urgent": 0.64},
                    decided_by_rule="seeded:e2e:quarantine-admit",
                    policy_version="e2e-v1",
                    message_ref={
                        "message_id": "<seeded-quarantine-apollo-admit@e2e.local>",
                        "mailbox": "INBOX",
                        "uidvalidity": 1,
                        "subject": "Apollo Project retained launch brief",
                        "from": "briefing@apollo.test",
                        "body": (
                            "The retained Apollo Project launch brief is ready for Ada Lovelace "
                            "to review."
                        ),
                        "raw_rfc822_b64": retained_admission_message,
                    },
                )
            )

        quarantined = (
            await session.execute(
                select(StreamTriageLedger).where(
                    StreamTriageLedger.stream_id == stream.id,
                    StreamTriageLedger.external_id == "seeded-quarantine-apollo-promo",
                )
            )
        ).scalar_one_or_none()
        if quarantined is None:
            session.add(
                StreamTriageLedger(
                    stream_id=stream.id,
                    external_id="seeded-quarantine-apollo-promo",
                    disposition=TriageDisposition.quarantined,
                    labels=["promotional"],
                    scores={"promotional": 0.91, "informational": 0.09},
                    decided_by_rule="seeded:e2e:quarantine-reject",
                    policy_version="e2e-v1",
                    message_ref={
                        "subject": "Apollo Project launch giveaway",
                        "from": "promotions@apollo.test",
                        "body": (
                            "Promotional launch copy mentioning Apollo Project, Hermione, "
                            "and Ada Lovelace so the quarantine page has one seeded row."
                        ),
                    },
                )
            )

        recoverable_failure = (
            await session.execute(
                select(Document).where(
                    Document.external_id == "seeded-reprocess-recoverable"
                )
            )
        ).scalar_one_or_none()
        if recoverable_failure is None:
            session.add(
                Document(
                    title="Apollo Project Recoverable Failure",
                    content_type="text/plain",
                    raw_content=(
                        b"Apollo Project recovery evidence lets Ada Lovelace verify "
                        b"Hermione's deterministic retry path."
                    ),
                    status=DocumentStatus.failed,
                    error_message="seeded recovery failure: retry is required",
                    source_id=file_source.id,
                    source_meta={"filename": "apollo-recovery.txt"},
                    external_id="seeded-reprocess-recoverable",
                )
            )

        terminal_failure = (
            await session.execute(
                select(Document).where(
                    Document.external_id == "seeded-reprocess-terminal"
                )
            )
        ).scalar_one_or_none()
        if terminal_failure is None:
            session.add(
                Document(
                    title="Apollo Project Terminal Retry Failure",
                    content_type="text/plain",
                    raw_content=b"",
                    status=DocumentStatus.failed,
                    error_message="seeded terminal failure: retry will re-run the worker",
                    source_id=file_source.id,
                    source_meta={"filename": "apollo-empty.txt"},
                    external_id="seeded-reprocess-terminal",
                )
            )

        await session.commit()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("reset", "seed"))
    args = parser.parse_args()

    if args.command == "reset":
        asyncio.run(reset_database())
    else:
        asyncio.run(seed_database())


if __name__ == "__main__":
    main()

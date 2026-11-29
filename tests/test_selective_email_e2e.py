"""Phase 5 deterministic selective-email product validation.

These tests deliberately exercise the real IMAP adapter, selective poller, and
Postgres ledger together.  Only the expensive document-processing boundary is
faked, so the tests can assert durable admission and identity semantics without
requiring an external IMAP host or AI service.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select, update

from lucid.config import settings
from lucid.db import async_session
from lucid.models.knowledge import (
    Document,
    DocumentStatus,
    EmailMessageLocation,
    Source,
    Stream,
    StreamKind,
    StreamTriageLedger,
    TriageDisposition,
)
from lucid.streams.service import create_stream


@dataclass
class FakeMessage:
    uid: int
    message_id: str | None
    flags: tuple[str, ...] = ()
    body: bytes = b""


@dataclass
class FakeMailbox:
    uidvalidity: int
    messages: list[FakeMessage] = field(default_factory=list)


class StatefulFakeImap:
    """Small IMAP4rev1 fake implementing the exact safe reads the poller uses."""

    def __init__(self, mailboxes: dict[str, FakeMailbox]):
        self.mailboxes = mailboxes
        self.selected: str | None = None
        self.body_fetches = 0
        self.metadata_fetches = 0
        self.flag_fetches: list[tuple[str, tuple[int, ...]]] = []
        self.fail_next_body_fetch = False

    @staticmethod
    def _mailbox_from_wire(value: str) -> str:
        return value.strip('"')

    @staticmethod
    def _uids(value: str) -> list[int]:
        result: list[int] = []
        for part in value.split(","):
            start, _, end = part.partition(":")
            if end:
                result.extend(range(int(start), int(end) + 1))
            else:
                result.append(int(start))
        return result

    def _current(self) -> FakeMailbox:
        assert self.selected is not None
        return self.mailboxes[self.selected]

    async def select(self, mailbox: str):
        self.selected = self._mailbox_from_wire(mailbox)
        current = self._current()
        return SimpleNamespace(
            result="OK",
            lines=[
                f"[UIDVALIDITY {current.uidvalidity}] UIDs valid".encode(),
                f"{len(current.messages)} EXISTS".encode(),
            ],
        )

    async def fetch(self, sequence_range: str, _spec: str):
        messages = sorted(self._current().messages, key=lambda message: message.uid)
        start, _, end = sequence_range.partition(":")
        first = int(start)
        last = int(end or start)
        lines = [
            f"{sequence} FETCH (UID {message.uid})".encode()
            for sequence, message in enumerate(messages, start=1)
            if first <= sequence <= last
        ]
        return SimpleNamespace(result="OK", lines=lines)

    async def uid_search(self, _kind: str, uid_range: str):
        first = int(uid_range.split(":", 1)[0])
        uids = [message.uid for message in self._current().messages if message.uid >= first]
        return SimpleNamespace(result="OK", lines=[f"SEARCH {' '.join(map(str, uids))}".encode()])

    async def uid(self, command: str, uid_set: str, spec: str):
        assert command == "FETCH"
        messages = {
            message.uid: message
            for message in self._current().messages
            if message.uid in set(self._uids(uid_set))
        }
        if spec == "(INTERNALDATE BODY.PEEK[])":
            self.body_fetches += 1
            if self.fail_next_body_fetch:
                self.fail_next_body_fetch = False
                return SimpleNamespace(result="NO", lines=[])
            message = messages[int(uid_set)]
            envelope = (
                f'1 FETCH (UID {message.uid} INTERNALDATE "10-Mar-2026 02:15:00 -0700" '
                f"BODY[] {{{len(message.body)}}}"
            ).encode()
            return SimpleNamespace(result="OK", lines=[envelope, message.body])
        if spec == "(UID FLAGS)":
            self.flag_fetches.append((self.selected or "", tuple(sorted(messages))))
            return SimpleNamespace(
                result="OK",
                lines=[
                    f"1 FETCH (UID {message.uid} FLAGS ({' '.join(message.flags)}))".encode()
                    for message in messages.values()
                ],
            )
        assert spec == "(UID FLAGS BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)])"
        self.metadata_fetches += len(messages)
        lines: list[bytes] = []
        for message in messages.values():
            lines.append(
                (
                    f"1 FETCH (UID {message.uid} FLAGS ({' '.join(message.flags)}) "
                    "BODY[HEADER.FIELDS (MESSAGE-ID)] {1}"
                ).encode()
            )
            if message.message_id:
                lines.append(f"Message-ID: {message.message_id}\r\n".encode())
            lines.append(b")")
        return SimpleNamespace(result="OK", lines=lines)

    async def logout(self):
        return SimpleNamespace(result="OK", lines=[])


def _message(uid: int, message_id: str | None, *flags: str) -> FakeMessage:
    header = f"Message-ID: {message_id}\r\n" if message_id else ""
    return FakeMessage(
        uid=uid,
        message_id=message_id,
        flags=flags,
        body=(
            f"From: sender@example.test\r\n{header}Subject: selective {uid}\r\n"
            "Content-Type: text/plain; charset=utf-8\r\n\r\n"
            f"Deterministic selective message {uid}.\r\n"
        ).encode(),
    )


async def _stream(stream_id):
    async with async_session() as session:
        return await session.get(Stream, stream_id)


async def _ledger_rows(stream_id):
    async with async_session() as session:
        return list(
            (
                await session.execute(
                    select(StreamTriageLedger)
                    .where(StreamTriageLedger.stream_id == stream_id)
                    .order_by(StreamTriageLedger.id)
                )
            ).scalars()
        )


async def _fake_indexer(calls: list[str], acquired, _source_name, stream_id, external_id):
    """Persist a ready document while treating pipeline/AI work as a mocked boundary."""
    calls.append(external_id)
    async with async_session() as session:
        source = (
            await session.execute(select(Source).where(Source.name == "email"))
        ).scalar_one_or_none()
        if source is None:
            source = Source(name="email")
            session.add(source)
            await session.flush()
        document = Document(
            title=acquired.title,
            content_type=acquired.content_type,
            status=DocumentStatus.ready,
            source_id=source.id,
            source_meta=acquired.meta,
            stream_id=stream_id,
            external_id=external_id,
        )
        session.add(document)
        await session.commit()
        return document.id


async def _poll_with_fake(stream_id, conn: StatefulFakeImap, indexed: list[str]) -> AsyncMock:
    from lucid.streams.service import _poll_email_stream

    stream = await _stream(stream_id)
    assert stream is not None

    async def fake_indexer(*args):
        return await _fake_indexer(indexed, *args)

    attachments = AsyncMock()
    with (
        patch("lucid.streams.service.resolve_stream_secret", new=AsyncMock(return_value="secret")),
        patch("lucid.ingest.streams.imap.connect_imap", new=AsyncMock(return_value=conn)),
        patch(
            "lucid.streams.service.ingest_stream_item",
            side_effect=fake_indexer,
        ),
        patch("lucid.streams.service.ingest_email_attachments", new=attachments),
    ):
        await _poll_email_stream(stream)
    return attachments


@pytest.mark.asyncio
async def test_stateful_flag_transition_indexes_once_without_unflagged_body_fetch():
    stream = await create_stream(
        kind=StreamKind.email,
        url="imap://stateful.example.test",
        config={"username": "ada@example.test", "mailboxes": ["INBOX"]},
    )
    message = _message(7, "<stateful@example.test>", "\\Seen")
    conn = StatefulFakeImap({"INBOX": FakeMailbox(101, [message])})
    indexed: list[str] = []

    first_attachments = await _poll_with_fake(stream.id, conn, indexed)
    first = (await _ledger_rows(stream.id))[0]
    assert first.disposition == TriageDisposition.skipped
    assert first.document_id is None
    assert first.message_ref is None
    assert first.source_version is None
    assert first.content_hash is None
    assert first.last_ingested_at is None
    assert first.signal_snapshot == {"matched": False, "flag": "\\Flagged"}
    assert first.capture_attempts == 0
    assert conn.body_fetches == 0
    assert indexed == []
    first_attachments.assert_not_awaited()

    message.flags = ("\\Seen", "\\Flagged")
    second_attachments = await _poll_with_fake(stream.id, conn, indexed)
    second = (await _ledger_rows(stream.id))[0]
    assert second.disposition == TriageDisposition.indexed
    assert second.document_id is not None
    assert second.signal_snapshot == {"matched": True, "flag": "\\Flagged"}
    assert second.last_ingested_at is not None
    assert second.capture_attempts == 1
    assert second.capture_last_error is None
    assert second.next_capture_retry_at is None
    assert second.source_version is None
    assert second.content_hash is None
    assert conn.body_fetches == 1
    assert indexed == ["<stateful@example.test>"]
    second_attachments.assert_awaited_once()

    async with async_session() as session:
        document = await session.get(Document, second.document_id)
        location = (
            await session.execute(
                select(EmailMessageLocation).where(EmailMessageLocation.ledger_id == second.id)
            )
        ).scalar_one()
    assert document is not None
    assert document.source_meta is not None
    assert document.source_meta["capture_signal"] == "\\Flagged"
    assert document.source_meta["capture_mailbox"] == "INBOX"
    assert document.source_meta["received_at"] == "2026-03-10T09:15:00+00:00"
    assert document.source_meta["received_at_source"] == "imap_internaldate"
    assert "flags" not in document.source_meta
    assert location.flags == ["\\Seen", "\\Flagged"]

    message.flags = ("\\Seen",)
    third_attachments = await _poll_with_fake(stream.id, conn, indexed)
    third = (await _ledger_rows(stream.id))[0]
    assert third.disposition == TriageDisposition.indexed
    assert third.document_id == second.document_id
    assert third.signal_snapshot == {"matched": True, "flag": "\\Flagged"}
    assert third.content_hash is None
    assert conn.body_fetches == 1
    assert indexed == ["<stateful@example.test>"]
    third_attachments.assert_not_awaited()

    async with async_session() as session:
        documents = list(
            (
                await session.execute(select(Document).where(Document.stream_id == stream.id))
            ).scalars()
        )
        unchanged_location = (
            await session.execute(
                select(EmailMessageLocation).where(EmailMessageLocation.ledger_id == third.id)
            )
        ).scalar_one()
    assert len(documents) == 1
    # Indexed rows are terminal for this feature, so an unstar does not even
    # rewrite the persisted signal/location snapshot or rerun enrichment.
    assert unchanged_location.flags == ["\\Seen", "\\Flagged"]


@pytest.mark.asyncio
async def test_stateful_mailbox_identity_deduplicates_message_ids_but_not_missing_ids():
    stream = await create_stream(
        kind=StreamKind.email,
        url="imap://identity.example.test",
        config={"username": "ada@example.test", "mailboxes": ["INBOX", "Archive"]},
    )
    moved_source = _message(20, None, "\\Flagged")
    moved_destination = _message(44, None, "\\Flagged")
    moved_destination.body = moved_source.body
    conn = StatefulFakeImap(
        {
            "INBOX": FakeMailbox(
                102,
                [
                    _message(1, "<same@example.test>", "\\Seen"),
                    _message(9, None, "\\Flagged"),
                    moved_source,
                ],
            ),
            "Archive": FakeMailbox(
                103,
                [
                    _message(1, "<same@example.test>", "\\Flagged"),
                    _message(9, None, "\\Flagged"),
                    moved_destination,
                ],
            ),
        }
    )
    indexed: list[str] = []

    attachments = await _poll_with_fake(stream.id, conn, indexed)
    rows = await _ledger_rows(stream.id)
    assert len(rows) == 5  # one shared Message-ID plus four deliberate no-ID identities
    assert len({row.external_id for row in rows}) == 5
    assert len(indexed) == 5
    assert indexed.count("<same@example.test>") == 1
    assert attachments.await_count == 5
    shared = next(row for row in rows if row.external_id == "<same@example.test>")
    async with async_session() as session:
        locations = list(
            (
                await session.execute(
                    select(EmailMessageLocation).where(EmailMessageLocation.ledger_id == shared.id)
                )
            ).scalars()
        )
    assert len(locations) == 2
    fallback_ids = [
        row.external_id for row in rows if row.external_id.startswith("imap-fallback:v1:")
    ]
    assert len(fallback_ids) == 4
    assert set(fallback_ids) == {
        "imap-fallback:v1:SU5CT1g:102:9",
        "imap-fallback:v1:SU5CT1g:102:20",
        "imap-fallback:v1:QXJjaGl2ZQ:103:9",
        "imap-fallback:v1:QXJjaGl2ZQ:103:44",
    }
    async with async_session() as session:
        document_ids = list(
            (
                await session.execute(select(Document.id).where(Document.stream_id == stream.id))
            ).scalars()
        )
    assert len(document_ids) == 5
    assert len(set(document_ids)) == 5


@pytest.mark.asyncio
async def test_stateful_pending_failure_retries_and_fair_recheck_and_resync(monkeypatch):
    monkeypatch.setattr(settings, "imap_signal_recheck_batch_size", 1)
    stream = await create_stream(
        kind=StreamKind.email,
        url="imap://recovery.example.test",
        config={"username": "ada@example.test", "mailboxes": ["INBOX"]},
    )
    first = _message(1, "<first@example.test>", "\\Seen")
    stale = _message(2, "<stale@example.test>", "\\Seen")
    failing = _message(3, "<retry@example.test>", "\\Flagged")
    conn = StatefulFakeImap({"INBOX": FakeMailbox(104, [first, stale, failing])})
    conn.fail_next_body_fetch = True
    indexed: list[str] = []

    await _poll_with_fake(stream.id, conn, indexed)
    rows = {row.external_id: row for row in await _ledger_rows(stream.id)}
    retry = rows["<retry@example.test>"]
    assert retry.disposition == TriageDisposition.pending
    assert retry.capture_attempts == 1
    assert retry.document_id is None
    assert retry.last_ingested_at is None
    assert retry.capture_last_error == "IMAP body fetch failed"
    assert retry.next_capture_retry_at is not None
    assert retry.next_capture_retry_at > datetime.now(UTC)

    async with async_session() as session:
        await session.execute(
            update(StreamTriageLedger)
            .where(StreamTriageLedger.id == retry.id)
            .values(next_capture_retry_at=datetime.now(UTC) - timedelta(seconds=1))
        )
        await session.execute(
            update(EmailMessageLocation)
            .where(EmailMessageLocation.ledger_id == rows["<stale@example.test>"].id)
            .values(last_checked_at=datetime.now(UTC) - timedelta(days=1))
        )
        await session.commit()

    stale.flags = ("\\Flagged",)
    await _poll_with_fake(stream.id, conn, indexed)
    assert conn.flag_fetches[-1] == ("INBOX", (2,))
    rows = {row.external_id: row for row in await _ledger_rows(stream.id)}
    assert rows["<retry@example.test>"].disposition == TriageDisposition.indexed
    assert rows["<retry@example.test>"].capture_attempts == 2
    assert rows["<retry@example.test>"].capture_last_error is None
    assert rows["<retry@example.test>"].next_capture_retry_at is None
    assert rows["<retry@example.test>"].last_ingested_at is not None
    assert rows["<stale@example.test>"].disposition == TriageDisposition.indexed
    assert indexed == ["<retry@example.test>", "<stale@example.test>"]

    conn.mailboxes["INBOX"] = FakeMailbox(105, [_message(8, "<first@example.test>", "\\Seen")])
    await _poll_with_fake(stream.id, conn, indexed)
    async with async_session() as session:
        first_locations = list(
            (
                await session.execute(
                    select(EmailMessageLocation)
                    .join(StreamTriageLedger)
                    .where(
                        StreamTriageLedger.stream_id == stream.id,
                        StreamTriageLedger.external_id == "<first@example.test>",
                    )
                    .order_by(EmailMessageLocation.uidvalidity)
                )
            ).scalars()
        )
    assert [
        (location.uidvalidity, location.uid, location.present) for location in first_locations
    ] == [
        (104, 1, False),
        (105, 8, True),
    ]
    assert conn.body_fetches == 3  # failed attempt, retry, then the fair reopened item

"""Exercise complete message reads without a database or IMAP server."""

import asyncio
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, call

import pytest

from lucid.ingest.streams import imap
from lucid.models.knowledge import StreamKind, TriageDisposition
from lucid.streams import service as streams
from lucid.triage import service as triage


class Mailbox:
    def __init__(self):
        self.flags = {1: set(), 2: {r"\Flagged"}, 3: {r"\Seen"}}
        self.logout = AsyncMock()

    async def select(self, mailbox):
        assert mailbox == "INBOX"

    async def uid(self, command, *args):
        if command == "SEARCH":
            assert args == ('HEADER Message-Id "<2@example.invalid>"',)
            return SimpleNamespace(result="OK", lines=[b"2"])
        assert command == "FETCH"
        uid, items = args
        if uid == "3":
            return SimpleNamespace(result="NO", lines=[])
        if items in {"(RFC822)", "(RFC822 UID)", "(BODY[])", "(BODY[] UID)"}:
            self.flags[int(uid)].add(r"\Seen")
        else:
            assert items in {"(INTERNALDATE BODY.PEEK[])", "(UID INTERNALDATE BODY.PEEK[])"}
        raw = f"Message-ID: <{uid}@example.invalid>\r\n\r\nMessage {uid}\r\n".encode()
        marker = f"{uid} FETCH (UID {uid} BODY[] {{{len(raw)}}}".encode()
        return SimpleNamespace(result="OK", lines=[marker, bytearray(raw), b")"])


@pytest.fixture
def mailbox(monkeypatch):
    conn = Mailbox()
    monkeypatch.setattr(imap, "connect_imap", AsyncMock(return_value=conn))
    monkeypatch.setattr(streams, "resolve_stream_secret", AsyncMock(return_value="fixture"))
    return conn


@pytest.mark.parametrize("cancelled", [False, True])
async def test_all_mail_peeks_and_preserves_poll_progress(mailbox, monkeypatch, cancelled):
    stream = SimpleNamespace(id=uuid.uuid4(), config={}, cursor={})
    monkeypatch.setattr(imap, "poll_imap_mailbox", AsyncMock(return_value=([1, 2, 3], 7, 3)))
    monkeypatch.setattr(triage, "get_email_triage_config", AsyncMock(return_value={}))
    ledger = AsyncMock(side_effect=[True, False])
    monkeypatch.setattr(triage, "ledger_entry_exists", ledger)
    monkeypatch.setattr(triage, "document_id_for_stream_item", AsyncMock(return_value=None))
    ingest = AsyncMock(side_effect=asyncio.CancelledError if cancelled else None)
    monkeypatch.setattr(streams, "_triage_and_ingest", ingest)
    cursor, success = AsyncMock(), AsyncMock()
    monkeypatch.setattr(streams, "update_stream_cursor", cursor)
    monkeypatch.setattr(streams, "record_stream_success", success)

    if cancelled:
        with pytest.raises(asyncio.CancelledError):
            await streams._poll_all_email_stream(stream)
        progressed = [1]
        success.assert_not_awaited()
    else:
        await streams._poll_all_email_stream(stream)
        progressed = [1, 2, 3]
        success.assert_awaited_once_with(stream.id)

    assert cursor.await_args_list == [
        call(stream.id, {"INBOX": {"uidvalidity": 7, "highest_uid": uid}}) for uid in progressed
    ]
    assert ledger.await_args_list == [
        call(stream.id, "<1@example.invalid>"),
        call(stream.id, "<2@example.invalid>"),
    ]
    ingest.assert_awaited_once()
    assert (
        ingest.await_args.kwargs["raw_rfc822"]
        == b"Message-ID: <2@example.invalid>\r\n\r\nMessage 2\r\n"
    )
    assert mailbox.flags == {1: set(), 2: {r"\Flagged"}, 3: {r"\Seen"}}
    mailbox.logout.assert_awaited_once()


async def test_quarantine_refetch_peeks_and_delivers_message_literal(mailbox, monkeypatch):
    sid, doc_id = uuid.uuid4(), uuid.uuid4()
    row = SimpleNamespace(
        disposition=TriageDisposition.quarantined,
        stream_id=sid,
        external_id="<2@example.invalid>",
        message_ref={"message_id": "<2@example.invalid>", "uidvalidity": 7},
    )
    sessions = MagicMock()
    session = sessions.return_value.__aenter__.return_value
    session.get.side_effect = [row, SimpleNamespace(kind=StreamKind.email, config={})]
    monkeypatch.setattr(triage, "async_session", sessions)
    acquire, ingest = AsyncMock(), AsyncMock(return_value=doc_id)
    monkeypatch.setattr(imap, "acquire_email_message", acquire)
    monkeypatch.setattr(streams, "ingest_stream_item", ingest)

    assert await triage.admit_quarantined(19) == doc_id
    acquire.assert_awaited_once_with(
        b"Message-ID: <2@example.invalid>\r\n\r\nMessage 2\r\n", sid, 2, 7
    )
    ingest.assert_awaited_once_with(acquire.return_value, "email", sid, row.external_id)
    assert mailbox.flags[2] == {r"\Flagged"}
    mailbox.logout.assert_awaited_once()

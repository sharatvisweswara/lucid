"""Tests for IMAP acquire adapter."""

import email
import uuid
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from unittest.mock import AsyncMock

import pytest

from hermione.ingest.streams.imap import (
    acquire_email_message,
    external_id_for_message,
    extract_attachments,
    imap_mailbox_wire_name,
    metadata_external_id,
    parse_metadata_fetch_lines,
    poll_imap_mailbox,
    poll_imap_metadata,
)


def _build_email(
    subject="Test",
    from_addr="sender@example.com",
    message_id="<test@example.com>",
    text_body=None,
    html_body=None,
    attachments=None,
) -> bytes:
    """Build an RFC822 email message."""
    if attachments or (text_body and html_body):
        msg = MIMEMultipart("alternative" if not attachments else "mixed")
    else:
        msg = MIMEMultipart("alternative")

    msg["Subject"] = subject
    msg["From"] = from_addr
    msg["To"] = "recipient@example.com"
    if message_id:
        msg["Message-ID"] = message_id

    if text_body:
        msg.attach(MIMEText(text_body, "plain"))
    if html_body:
        msg.attach(MIMEText(html_body, "html"))
    if attachments:
        from email import encoders
        from email.mime.base import MIMEBase

        for data, filename, mime_type in attachments:
            main, sub = mime_type.split("/", 1)
            part = MIMEBase(main, sub)
            part.set_payload(data)
            encoders.encode_base64(part)
            part.add_header("Content-Disposition", "attachment", filename=filename)
            msg.attach(part)

    return msg.as_bytes()


def _make_imap_response(result: str, lines: list):
    import aioimaplib

    return aioimaplib.Response(result=result, lines=lines)


# ---------------------------------------------------------------------------
# external_id_for_message
# ---------------------------------------------------------------------------


def test_external_id_uses_message_id():
    raw = _build_email(message_id="<unique@example.com>")
    msg = email.message_from_bytes(raw)
    eid = external_id_for_message(msg, uid=1, uidvalidity=999)
    assert eid == "<unique@example.com>"


def test_external_id_fallback_to_uid_uidvalidity():
    raw = _build_email(message_id=None)
    msg = email.message_from_bytes(raw)
    eid = external_id_for_message(msg, uid=42, uidvalidity=12345)
    assert eid == "12345:42"


@pytest.mark.parametrize(
    ("mailbox", "expected"),
    [
        ("Archive", "imap-fallback:v1:QXJjaGl2ZQ:12345:42"),
        ("INBOX", "imap-fallback:v1:SU5CT1g:12345:42"),
        ("inbox", "imap-fallback:v1:SU5CT1g:12345:42"),
        ("Projects/2026", "imap-fallback:v1:UHJvamVjdHMvMjAyNg:12345:42"),
        ("Réunions", "imap-fallback:v1:UsOpdW5pb25z:12345:42"),
    ],
)
def test_metadata_external_id_uses_canonical_mailbox_safe_fallback(mailbox, expected):
    assert metadata_external_id(None, mailbox=mailbox, uidvalidity=12345, uid=42) == expected


def test_metadata_external_id_prefers_message_id():
    assert (
        metadata_external_id("<unique@example.com>", mailbox="Archive", uidvalidity=12345, uid=42)
        == "<unique@example.com>"
    )


@pytest.mark.parametrize(
    ("uidvalidity", "uid"),
    [(0, 1), (1, 0), (-1, 1), (1, -1), (2**32, 1), (1, 2**32), (True, 1)],
)
def test_metadata_external_id_rejects_out_of_range_imap_identifiers(uidvalidity, uid):
    with pytest.raises(ValueError):
        metadata_external_id(None, mailbox="INBOX", uidvalidity=uidvalidity, uid=uid)


@pytest.mark.parametrize(
    ("mailbox", "expected"),
    [
        ("Knowledge Base", '"Knowledge Base"'),
        ('Receipts "Paid"', '"Receipts \\"Paid\\""'),
        ("Réunions", '"R&AOk-unions"'),
        ("R&D", '"R&-D"'),
    ],
)
def test_imap_mailbox_wire_name_quotes_and_modified_utf7_encodes(mailbox, expected):
    assert imap_mailbox_wire_name(mailbox) == expected


def test_parse_metadata_fetch_lines_parses_batched_headers_flags_and_missing_records():
    records = parse_metadata_fetch_lines(
        [
            b"1 FETCH (UID 101 FLAGS (\\Seen \\Flagged) BODY[HEADER.FIELDS (MESSAGE-ID)] {31}",
            b"Message-ID: <one@example.com>\r\n",
            b")",
            b"2 FETCH (UID 102 FLAGS (\\Answered) BODY[HEADER.FIELDS (MESSAGE-ID)] {2}",
            b"\r\n",
            b")",
            b"3 FETCH (FLAGS (\\Seen) BODY[HEADER.FIELDS (MESSAGE-ID)] {35}",
            b"Message-ID: <missing-uid@example.com>\r\n",
            b")",
        ],
        mailbox="inbox",
        uidvalidity=99,
    )

    actual = [(record.mailbox, record.uid, record.message_id, record.flags) for record in records]
    assert actual == [
        ("INBOX", 101, "<one@example.com>", ("\\Seen", "\\Flagged")),
        ("INBOX", 102, None, ("\\Answered",)),
    ]
    assert records[1].external_id == "imap-fallback:v1:SU5CT1g:99:102"


def test_parse_metadata_fetch_lines_handles_mixed_fragments_and_isolates_missing_uid_record():
    records = parse_metadata_fetch_lines(
        [
            "1 FETCH (UID 101 FLAGS (\\Seen   custom-flag) "
            "BODY[HEADER.FIELDS (MESSAGE-ID)] {31}",
            bytearray(b"Message-ID: <one@example.com>\r\n"),
            ")",
            b"2 FETCH (FLAGS (\\Flagged) BODY[HEADER.FIELDS (MESSAGE-ID)] {35}",
            "Message-ID: <must-not-leak@example.com>\r\n",
            b")",
            b"malformed UID 999 without a FETCH envelope",
        ],
        mailbox="Archive",
        uidvalidity=99,
    )

    assert [(record.uid, record.message_id, record.flags) for record in records] == [
        (101, "<one@example.com>", ("\\Seen", "custom-flag"))
    ]


@pytest.mark.asyncio
async def test_poll_imap_metadata_fetches_batched_headers_with_body_peek_and_resumes_missing_uid():
    conn = AsyncMock()
    conn.select = AsyncMock(
        return_value=_make_imap_response("OK", [b"[UIDVALIDITY 1000] UIDs valid", b"2 EXISTS"])
    )
    conn.fetch = AsyncMock(
        return_value=_make_imap_response("OK", [b"1 FETCH (UID 10)", b"2 FETCH (UID 11)"])
    )
    conn.uid = AsyncMock(
        return_value=_make_imap_response(
            "OK",
            [
                b"1 FETCH (UID 11 FLAGS (\\Flagged) BODY[HEADER.FIELDS (MESSAGE-ID)] {33}",
                b"Message-ID: <eleven@example.com>\r\n",
                b")",
                b"3 FETCH (UID 999 FLAGS (\\Flagged))",
            ],
        )
    )

    result = await poll_imap_metadata(
        conn,
        "inbox",
        {},
        initial_backfill_count=2,
        metadata_batch_size=2,
    )

    assert [record.uid for record in result.records] == [11]
    assert result.cursor == {
        "uidvalidity": 1000,
        "highest_uid": 11,
        "pending_metadata_uids": [10],
        "resync": None,
    }
    conn.uid.assert_awaited_once_with(
        "FETCH", "10:11", "(UID FLAGS BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)])"
    )
    conn.select.assert_awaited_once_with('"INBOX"')


@pytest.mark.asyncio
async def test_poll_imap_metadata_resumes_pending_metadata_before_discovery():
    conn = AsyncMock()
    conn.select = AsyncMock(
        return_value=_make_imap_response("OK", [b"[UIDVALIDITY 1000] UIDs valid", b"2 EXISTS"])
    )
    conn.uid = AsyncMock(
        return_value=_make_imap_response(
            "OK",
            [
                b"1 FETCH (UID 10 FLAGS (\\Seen) BODY[HEADER.FIELDS (MESSAGE-ID)] {2}",
                b"\r\n",
                b")",
            ],
        )
    )
    conn.uid_search = AsyncMock(return_value=_make_imap_response("OK", []))

    result = await poll_imap_metadata(
        conn,
        "INBOX",
        {"uidvalidity": 1000, "highest_uid": 11, "pending_metadata_uids": [10]},
        initial_backfill_count=2,
        metadata_batch_size=1,
    )

    assert [record.uid for record in result.records] == [10]
    assert result.cursor == {
        "uidvalidity": 1000,
        "highest_uid": 11,
        "pending_metadata_uids": [],
        "resync": None,
    }


@pytest.mark.asyncio
async def test_poll_imap_metadata_uidvalidity_resync_is_newest_first_and_budgeted():
    conn = AsyncMock()
    conn.select = AsyncMock(
        return_value=_make_imap_response("OK", [b"[UIDVALIDITY 2000] UIDs valid", b"5 EXISTS"])
    )
    conn.fetch = AsyncMock(
        return_value=_make_imap_response("OK", [b"4 FETCH (UID 104)", b"5 FETCH (UID 105)"])
    )
    conn.uid = AsyncMock(
        return_value=_make_imap_response(
            "OK",
            [
                b"4 FETCH (UID 104 FLAGS () BODY[HEADER.FIELDS (MESSAGE-ID)] {2}",
                b"\r\n",
                b")",
                b"5 FETCH (UID 105 FLAGS (\\Flagged) BODY[HEADER.FIELDS (MESSAGE-ID)] {2}",
                b"\r\n",
                b")",
            ],
        )
    )

    result = await poll_imap_metadata(
        conn,
        "Archive",
        {"uidvalidity": 1000, "highest_uid": 500},
        initial_backfill_count=20,
        metadata_batch_size=2,
    )

    assert [record.uid for record in result.records] == [105, 104]
    assert result.cursor == {
        "uidvalidity": 2000,
        "highest_uid": 105,
        "pending_metadata_uids": [],
        "resync": {"next_sequence": 3, "uidvalidity": 2000},
    }
    conn.fetch.assert_awaited_once_with("4:5", "(UID)")


@pytest.mark.asyncio
async def test_poll_imap_metadata_resync_interleaves_new_arrivals_without_skipping_old_sequences():
    conn = AsyncMock()
    conn.select = AsyncMock(
        side_effect=[
            _make_imap_response("OK", [b"[UIDVALIDITY 2000] UIDs valid", b"5 EXISTS"]),
            _make_imap_response("OK", [b"[UIDVALIDITY 2000] UIDs valid", b"6 EXISTS"]),
        ]
    )
    conn.fetch = AsyncMock(
        side_effect=[
            _make_imap_response("OK", [b"4 FETCH (UID 104)", b"5 FETCH (UID 105)"]),
            _make_imap_response("OK", [b"3 FETCH (UID 103)"]),
        ]
    )
    conn.uid_search = AsyncMock(return_value=_make_imap_response("OK", [b"106"]))
    conn.uid = AsyncMock(
        side_effect=[
            _make_imap_response(
                "OK",
                [
                    b"4 FETCH (UID 104 FLAGS ()) BODY[HEADER.FIELDS (MESSAGE-ID)] {2}",
                    b"\r\n",
                    b")",
                    b"5 FETCH (UID 105 FLAGS ()) BODY[HEADER.FIELDS (MESSAGE-ID)] {2}",
                    b"\r\n",
                    b")",
                ],
            ),
            _make_imap_response(
                "OK",
                [
                    b"3 FETCH (UID 103 FLAGS ()) BODY[HEADER.FIELDS (MESSAGE-ID)] {2}",
                    b"\r\n",
                    b")",
                    b"6 FETCH (UID 106 FLAGS (\\Flagged)) "
                    b"BODY[HEADER.FIELDS (MESSAGE-ID)] {2}",
                    b"\r\n",
                    b")",
                ],
            ),
        ]
    )

    first = await poll_imap_metadata(
        conn,
        "Archive",
        {"uidvalidity": 1000, "highest_uid": 500},
        initial_backfill_count=20,
        metadata_batch_size=2,
    )
    second = await poll_imap_metadata(
        conn,
        "Archive",
        first.cursor,
        initial_backfill_count=20,
        metadata_batch_size=2,
    )

    assert [record.uid for record in first.records] == [105, 104]
    assert [record.uid for record in second.records] == [106, 103]
    assert second.cursor == {
        "uidvalidity": 2000,
        "highest_uid": 106,
        "pending_metadata_uids": [],
        "resync": {"next_sequence": 2, "uidvalidity": 2000},
    }
    conn.uid_search.assert_awaited_once_with("UID", "106:*")


@pytest.mark.asyncio
async def test_poll_imap_metadata_discovers_sparse_uids_without_assuming_dense_values():
    conn = AsyncMock()
    conn.select = AsyncMock(
        return_value=_make_imap_response(
            "OK", ["* OK [UIDVALIDITY 1000] UIDs valid", "* 12 EXISTS"]
        )
    )
    conn.uid_search = AsyncMock(
        return_value=_make_imap_response(
            "OK", ["SEARCH 500 900", b"SEARCH completed in 999 seconds"]
        )
    )
    conn.uid = AsyncMock(
        return_value=_make_imap_response(
            "OK",
            [
                b"11 FETCH (UID 500 FLAGS ()) BODY[HEADER.FIELDS (MESSAGE-ID)] {2}",
                b"\r\n",
                b")",
            ],
        )
    )

    result = await poll_imap_metadata(
        conn,
        "INBOX",
        {"uidvalidity": 1000, "highest_uid": 10},
        initial_backfill_count=20,
        metadata_batch_size=1,
    )

    assert [record.uid for record in result.records] == [500]
    assert result.cursor["highest_uid"] == 500
    conn.uid_search.assert_awaited_once_with("UID", "11:*")


@pytest.mark.asyncio
async def test_poll_imap_metadata_zero_backfill_establishes_high_water_without_header_fetch():
    conn = AsyncMock()
    conn.select = AsyncMock(
        return_value=_make_imap_response("OK", [b"[UIDVALIDITY 1000] UIDs valid", b"5 EXISTS"])
    )
    conn.fetch = AsyncMock(return_value=_make_imap_response("OK", [b"5 FETCH (UID 105)"]))
    conn.uid = AsyncMock()

    result = await poll_imap_metadata(
        conn,
        "INBOX",
        {},
        initial_backfill_count=0,
        metadata_batch_size=20,
    )

    assert result.records == ()
    assert result.cursor == {
        "uidvalidity": 1000,
        "highest_uid": 105,
        "pending_metadata_uids": [],
        "resync": None,
    }
    conn.fetch.assert_awaited_once_with("5", "(UID)")
    conn.uid.assert_not_awaited()


@pytest.mark.asyncio
async def test_poll_imap_metadata_does_not_advance_resync_past_omitted_sequence_record():
    conn = AsyncMock()
    conn.select = AsyncMock(
        return_value=_make_imap_response("OK", [b"[UIDVALIDITY 2000] UIDs valid", b"5 EXISTS"])
    )
    conn.fetch = AsyncMock(return_value=_make_imap_response("OK", [b"5 FETCH (UID 105)"]))
    conn.uid_search = AsyncMock(return_value=_make_imap_response("OK", []))

    with pytest.raises(RuntimeError, match="incomplete"):
        await poll_imap_metadata(
            conn,
            "INBOX",
            {
                "uidvalidity": 2000,
                "highest_uid": 105,
                "pending_metadata_uids": [],
                "resync": {"uidvalidity": 2000, "next_sequence": 5},
            },
            initial_backfill_count=20,
            metadata_batch_size=2,
        )


@pytest.mark.parametrize("initial_backfill_count", [-1, 501, True])
@pytest.mark.asyncio
async def test_poll_imap_metadata_rejects_invalid_initial_backfill_budget(initial_backfill_count):
    with pytest.raises(ValueError, match="initial_backfill_count"):
        await poll_imap_metadata(
            AsyncMock(),
            "INBOX",
            {},
            initial_backfill_count=initial_backfill_count,
            metadata_batch_size=20,
        )


@pytest.mark.asyncio
async def test_poll_imap_metadata_chunks_initial_discovery_and_header_fetches():
    conn = AsyncMock()
    conn.select = AsyncMock(
        return_value=_make_imap_response("OK", [b"[UIDVALIDITY 1000] UIDs valid", b"201 EXISTS"])
    )
    first_chunk = [f"{index} FETCH (UID {index})".encode() for index in range(1, 201)]
    conn.fetch = AsyncMock(
        side_effect=[
            _make_imap_response("OK", first_chunk),
            _make_imap_response("OK", [b"201 FETCH (UID 201)"]),
        ]
    )
    conn.uid = AsyncMock(return_value=_make_imap_response("OK", []))

    result = await poll_imap_metadata(
        conn,
        "INBOX",
        {},
        initial_backfill_count=201,
        metadata_batch_size=201,
    )

    assert result.records == ()
    assert result.cursor["pending_metadata_uids"] == list(range(201, 0, -1))
    assert conn.fetch.await_count == 2
    assert conn.uid.await_count == 2


# ---------------------------------------------------------------------------
# acquire_email_message — body preference
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_acquire_email_prefers_informative_text_plain():
    raw = _build_email(
        text_body="Hello plain text with the real message and next steps.",
        html_body="<html><body>Hello HTML</body></html>",
    )
    result = await acquire_email_message(
        raw_rfc822=raw,
        stream_id=uuid.uuid4(),
        uid=1,
        uidvalidity=999,
    )
    assert b"Hello plain text" in result.raw_bytes
    assert result.content_type == "text/plain"
    assert result.meta["email_body_source"] == "plain"


@pytest.mark.asyncio
async def test_acquire_email_prefers_html_over_plain_stub():
    raw = _build_email(
        text_body="View this email in your browser.",
        html_body=(
            "<html><body><h1>Quarterly planning</h1>"
            "<p>The launch review moved to Friday at 10am.</p></body></html>"
        ),
    )
    result = await acquire_email_message(
        raw_rfc822=raw,
        stream_id=uuid.uuid4(),
        uid=1,
        uidvalidity=999,
    )
    assert b"Quarterly planning" in result.raw_bytes
    assert result.content_type == "text/html"
    assert result.meta["email_body_source"] == "html"


@pytest.mark.asyncio
async def test_acquire_email_html_only():
    raw = _build_email(html_body="<html><body>Only HTML</body></html>")
    result = await acquire_email_message(
        raw_rfc822=raw,
        stream_id=uuid.uuid4(),
        uid=2,
        uidvalidity=999,
    )
    assert len(result.raw_bytes) > 0
    assert result.content_type in ("text/html", "text/plain")


@pytest.mark.asyncio
async def test_acquire_email_sets_meta():
    raw = _build_email(
        subject="Test Subject",
        from_addr="alice@example.com",
        message_id="<meta-test@example.com>",
        text_body="Body text",
    )
    result = await acquire_email_message(
        raw_rfc822=raw,
        stream_id=uuid.uuid4(),
        uid=3,
        uidvalidity=888,
    )
    assert result.meta.get("from") == "alice@example.com"
    assert result.meta.get("subject") == "Test Subject"
    assert result.meta.get("uid") == 3


@pytest.mark.asyncio
async def test_acquire_email_decodes_mime_encoded_subject():
    encoded_subject = (
        "=?UTF-8?B?U2hpcHBlZDogIlphcmJlZSdzIEtpZHMgU2w=?= "
        "=?UTF-8?B?ZWVwLi4uIiBhbmQg4oGmMuKBqSBtb3JlIGl0ZW1z?="
    )
    raw = _build_email(
        subject=encoded_subject,
        text_body="Body text",
    )
    result = await acquire_email_message(
        raw_rfc822=raw,
        stream_id=uuid.uuid4(),
        uid=5,
        uidvalidity=888,
    )
    assert result.title == 'Shipped: "Zarbee\'s Kids Sleep..." and ⁦2⁩ more items'
    assert result.meta.get("subject") == 'Shipped: "Zarbee\'s Kids Sleep..." and ⁦2⁩ more items'


@pytest.mark.asyncio
async def test_acquire_email_empty_body_returns_empty_bytes():
    raw = _build_email(message_id="<empty@example.com>")
    result = await acquire_email_message(
        raw_rfc822=raw,
        stream_id=uuid.uuid4(),
        uid=4,
        uidvalidity=888,
    )
    assert result.raw_bytes == b""


# ---------------------------------------------------------------------------
# extract_attachments
# ---------------------------------------------------------------------------


def test_extract_attachments_returns_pdf():
    pdf_data = b"%PDF-1.4 fake pdf content"
    raw = _build_email(
        text_body="Email body",
        attachments=[(pdf_data, "report.pdf", "application/pdf")],
    )
    msg = email.message_from_bytes(raw)
    attachments = extract_attachments(msg, max_bytes=10 * 1024 * 1024)
    assert len(attachments) == 1
    assert attachments[0][1] == "report.pdf"
    assert attachments[0][0] == pdf_data


def test_extract_attachments_skips_oversized():
    big_data = b"x" * 100
    raw = _build_email(
        text_body="Email body",
        attachments=[(big_data, "big.pdf", "application/pdf")],
    )
    msg = email.message_from_bytes(raw)
    attachments = extract_attachments(msg, max_bytes=50)  # limit to 50 bytes
    assert len(attachments) == 0


def test_extract_attachments_skips_non_pdf_docx():
    raw = _build_email(
        text_body="Email body",
        attachments=[(b"image data", "photo.jpg", "image/jpeg")],
    )
    msg = email.message_from_bytes(raw)
    attachments = extract_attachments(msg, max_bytes=10 * 1024 * 1024)
    assert len(attachments) == 0


# ---------------------------------------------------------------------------
# poll_imap_mailbox — UIDVALIDITY handling
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_poll_imap_mailbox_uidvalidity_unchanged():
    """Incremental poll uses UID FETCH from highest_uid+1."""
    conn = AsyncMock()
    conn.select = AsyncMock(
        return_value=_make_imap_response("OK", [b"[UIDVALIDITY 1000] UIDs valid", b"10 EXISTS"])
    )
    conn.uid = AsyncMock(
        return_value=_make_imap_response(
            "OK",
            [
                b"10 FETCH (UID 101 FLAGS (\\Seen))",
                b"11 FETCH (UID 102 FLAGS ())",
                b"OK UID FETCH completed",
            ],
        )
    )

    cursor = {"uidvalidity": 1000, "highest_uid": 100}
    messages, new_uidvalidity, new_highest_uid = await poll_imap_mailbox(conn, "INBOX", cursor)

    conn.uid.assert_called()
    assert new_uidvalidity == 1000
    assert set(messages) == {101, 102}
    assert new_highest_uid == 102


@pytest.mark.asyncio
async def test_poll_imap_mailbox_uidvalidity_changed_resets_cursor():
    """UIDVALIDITY change resets cursor; initial fetch uses seq-number FETCH."""
    conn = AsyncMock()
    conn.select = AsyncMock(
        return_value=_make_imap_response("OK", [b"[UIDVALIDITY 9999] UIDs valid", b"5 EXISTS"])
    )
    # Initial fetch goes through conn.fetch (sequence numbers), not conn.uid
    conn.fetch = AsyncMock(
        return_value=_make_imap_response(
            "OK",
            [
                b"1 FETCH (UID 1)",
                b"2 FETCH (UID 2)",
                b"3 FETCH (UID 3)",
                b"4 FETCH (UID 4)",
                b"5 FETCH (UID 5)",
                b"OK FETCH completed",
            ],
        )
    )

    cursor = {"uidvalidity": 1000, "highest_uid": 500}
    messages, new_uidvalidity, new_highest_uid = await poll_imap_mailbox(
        conn, "INBOX", cursor, backfill_count=10
    )

    conn.fetch.assert_called()
    assert new_uidvalidity == 9999
    assert set(messages) == {1, 2, 3, 4, 5}
    assert new_highest_uid == 5


@pytest.mark.asyncio
async def test_poll_imap_mailbox_no_new_messages():
    """When incremental FETCH returns no UID lines, returns empty list."""
    conn = AsyncMock()
    conn.select = AsyncMock(
        return_value=_make_imap_response("OK", [b"[UIDVALIDITY 1000] UIDs valid", b"5 EXISTS"])
    )
    conn.uid = AsyncMock(return_value=_make_imap_response("OK", [b"OK UID FETCH completed"]))

    cursor = {"uidvalidity": 1000, "highest_uid": 100}
    messages, new_uidvalidity, new_highest_uid = await poll_imap_mailbox(conn, "INBOX", cursor)

    assert messages == []
    assert new_highest_uid == 100


@pytest.mark.asyncio
async def test_poll_imap_mailbox_initial_uses_seq_fetch():
    """Initial poll (empty cursor) uses sequence-number FETCH, not UID FETCH."""
    conn = AsyncMock()
    conn.select = AsyncMock(
        return_value=_make_imap_response("OK", [b"[UIDVALIDITY 1000] UIDs valid", b"100 EXISTS"])
    )
    conn.fetch = AsyncMock(
        return_value=_make_imap_response(
            "OK",
            [b"96 FETCH (UID 200)", b"97 FETCH (UID 201)", b"OK FETCH completed"],
        )
    )

    messages, new_uidvalidity, new_highest_uid = await poll_imap_mailbox(
        conn, "INBOX", {}, backfill_count=5
    )

    conn.fetch.assert_called()
    assert new_uidvalidity == 1000
    assert set(messages) == {200, 201}
    assert new_highest_uid == 201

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
    poll_imap_mailbox,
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

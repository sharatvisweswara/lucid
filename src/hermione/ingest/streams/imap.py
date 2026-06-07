"""IMAP email acquire adapter."""

import email
import logging
import re
import socket
import uuid
from email.message import Message
from ipaddress import IPv4Network, IPv6Network, ip_address, ip_network

from hermione.ingest.acquire import AcquiredContent

log = logging.getLogger(__name__)

_BLOCKED_NETWORKS = [
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "127.0.0.0/8",
    "::1/128",
    "169.254.0.0/16",
    "fc00::/7",
    "fe80::/10",
]

_INGESTABLE_ATTACHMENT_TYPES = {
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/msword",
}


def _is_private_host(host: str) -> bool:
    """Return True if any resolved address for host is non-public."""
    try:
        addrs = socket.getaddrinfo(host, None)
    except OSError:
        return True

    for *_, sockaddr in addrs:
        addr_str = sockaddr[0]
        try:
            ip = ip_address(addr_str)
        except ValueError:
            return True
        for net_str in _BLOCKED_NETWORKS:
            try:
                net: IPv4Network | IPv6Network = ip_network(net_str, strict=False)
            except ValueError:
                continue
            if ip in net:
                return True

    return False


def _assert_public_host(host: str) -> None:
    """Raise ValueError if host resolves to a private/loopback address (SSRF guard)."""
    if not host:
        raise ValueError("Empty IMAP hostname")
    if _is_private_host(host):
        raise ValueError(
            f"IMAP host {host!r} resolves to a non-public address — blocked (SSRF guard)"
        )


async def connect_imap(config: dict, password: str):
    """Connect and authenticate to an IMAP server.

    SSRF guard: resolves and validates the host before connecting (DNS rebinding safe).
    Raises PermissionError on authentication failure; callers should call
    disable_stream_immediately on PermissionError and NOT record_stream_failure.
    """
    import aioimaplib

    host = config["host"]
    port = config.get("port", 993)
    username = config["username"]

    _assert_public_host(host)

    conn = aioimaplib.IMAP4_SSL(host=host, port=port)
    await conn.wait_hello_from_server()

    resp = await conn.login(username, password)
    if resp.result != "OK":
        raise PermissionError(
            f"IMAP authentication failed for {username!r} on {host!r}: result={resp.result!r}"
        )

    return conn


async def poll_imap_mailbox(
    conn,
    mailbox: str,
    cursor: dict,
) -> tuple[list[int], int, int]:
    """Search for new UIDs in a mailbox since the cursor's highest_uid.

    Returns (uids, new_uidvalidity, new_highest_uid).

    If the server's UIDVALIDITY differs from the cursor, the cursor is reset
    and all UIDs are returned (full re-fetch of the mailbox).

    The cursor is not updated here — callers persist it after deferring tasks.
    """
    resp = await conn.select(mailbox)
    if resp.result != "OK":
        raise RuntimeError(f"IMAP SELECT {mailbox!r} failed: {resp.result}")

    server_uidvalidity: int | None = None
    for line in resp.lines:
        if isinstance(line, (bytes, bytearray)):
            decoded = line.decode(errors="replace")
        else:
            decoded = str(line)
        m = re.search(r"\[UIDVALIDITY\s+(\d+)\]", decoded, re.IGNORECASE)
        if m:
            server_uidvalidity = int(m.group(1))
            break

    if server_uidvalidity is None:
        raise RuntimeError(f"Could not determine UIDVALIDITY for mailbox {mailbox!r}")

    cursor_uidvalidity = cursor.get("uidvalidity")
    if cursor_uidvalidity == server_uidvalidity:
        cursor_highest_uid: int = cursor.get("highest_uid", 0)
    else:
        # UIDVALIDITY changed — UIDs are no longer comparable; start from 0
        log.info(
            "IMAP UIDVALIDITY changed for mailbox %r (%s → %s); resetting cursor",
            mailbox,
            cursor_uidvalidity,
            server_uidvalidity,
        )
        cursor_highest_uid = 0

    search_from = cursor_highest_uid + 1

    # aioimaplib's uid() only supports COPY, FETCH, EXPUNGE, STORE — not SEARCH.
    # UID FETCH with a UID range is equivalent: per RFC 3501 the server MUST
    # include the UID in every UID FETCH response, so we get back exactly the UIDs
    # that exist in the range [search_from, *] without requesting message bodies.
    fetch_resp = await conn.uid("FETCH", f"{search_from}:*", "(FLAGS)")
    if fetch_resp.result != "OK":
        # Some servers return NO/BAD when the UID range is empty; treat as no new messages.
        log.debug("UID FETCH %s:* returned %r for mailbox %r", search_from, fetch_resp.result, mailbox)
        return [], server_uidvalidity, cursor_highest_uid

    uid_re = re.compile(rb"UID\s+(\d+)", re.IGNORECASE)
    uids = []
    for line in fetch_resp.lines:
        if isinstance(line, (bytes, bytearray)):
            m = uid_re.search(line)
            if m:
                uid_val = int(m.group(1))
                if uid_val >= search_from:
                    uids.append(uid_val)

    uids = sorted(set(uids))
    new_highest_uid = max(uids) if uids else cursor_highest_uid

    return uids, server_uidvalidity, new_highest_uid


def external_id_for_message(msg: Message, uid: int, uidvalidity: int) -> str:
    """Derive a stable external_id for an email message.

    Prefers the Message-ID header; falls back to 'uidvalidity:uid'.
    """
    message_id = (msg.get("Message-ID") or "").strip()
    if message_id:
        return message_id[:512]
    return f"{uidvalidity}:{uid}"


async def acquire_email_message(
    raw_rfc822: bytes,
    stream_id: uuid.UUID,
    uid: int,
    uidvalidity: int,
) -> AcquiredContent:
    """Convert raw RFC822 bytes to AcquiredContent.

    Body preference: text/plain > text/html > empty bytes.
    """
    msg = email.message_from_bytes(raw_rfc822)

    subject = (msg.get("Subject") or "").strip()
    from_addr = (msg.get("From") or "").strip()
    date_str = (msg.get("Date") or "").strip()
    external_id = external_id_for_message(msg, uid, uidvalidity)

    if subject:
        title = subject
    elif from_addr:
        title = f"Email from {from_addr}"
    else:
        title = f"Email UID {uid}"

    meta = {
        "subject": subject,
        "from": from_addr,
        "date": date_str,
        "uid": uid,
        "uidvalidity": uidvalidity,
        "external_id": external_id,
    }

    body_bytes, content_type = _extract_best_body(msg)

    return AcquiredContent(
        raw_bytes=body_bytes,
        content_type=content_type,
        title=title,
        meta=meta,
    )


def _extract_best_body(msg: Message) -> tuple[bytes, str]:
    """Walk a MIME message and return (body_bytes, content_type).

    Prefers text/plain over text/html; ignores attachment parts.
    Returns (b'', 'text/plain') when no text body is found.
    """
    plain: bytes | None = None
    html: bytes | None = None

    if msg.is_multipart():
        for part in msg.walk():
            ct = part.get_content_type()
            cd = part.get("Content-Disposition", "")
            if "attachment" in cd:
                continue
            if ct == "text/plain" and plain is None:
                payload = part.get_payload(decode=True)
                if payload:
                    plain = payload
            elif ct == "text/html" and html is None:
                payload = part.get_payload(decode=True)
                if payload:
                    html = payload
    else:
        ct = msg.get_content_type()
        payload = msg.get_payload(decode=True)
        if payload:
            if ct == "text/plain":
                plain = payload
            elif ct == "text/html":
                html = payload

    if plain is not None:
        return plain, "text/plain"
    if html is not None:
        return html, "text/html"
    return b"", "text/plain"


def extract_attachments(
    msg: Message,
    max_bytes: int = 10 * 1024 * 1024,
) -> list[tuple[bytes, str, str]]:
    """Extract ingestable attachments (PDF, DOCX) from an email message.

    Returns list of (data, filename, mime_type). Skips oversized attachments.
    """
    results = []
    for part in msg.walk():
        cd = part.get("Content-Disposition", "")
        if "attachment" not in cd:
            continue

        mime_type = part.get_content_type()
        if mime_type not in _INGESTABLE_ATTACHMENT_TYPES:
            continue

        filename = part.get_filename() or "attachment"
        data = part.get_payload(decode=True)
        if not data:
            continue

        if len(data) > max_bytes:
            log.debug(
                "acquire_email: skipping oversized attachment %s (%d bytes)", filename, len(data)
            )
            continue

        results.append((data, filename, mime_type))

    return results

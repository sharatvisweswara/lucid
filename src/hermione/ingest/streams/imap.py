"""IMAP email acquire adapter."""

import email
import html
import logging
import re
import socket
import uuid
from email.header import decode_header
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


def decode_mail_header(value: str) -> str:
    """Decode RFC 2047 encoded headers into normal Unicode text."""
    if not value:
        return ""

    decoded_parts: list[str] = []
    for part, charset in decode_header(value):
        if isinstance(part, bytes):
            if charset:
                decoded_parts.append(part.decode(charset, errors="replace"))
            else:
                decoded_parts.append(part.decode("utf-8", errors="replace"))
        else:
            decoded_parts.append(part)

    return "".join(decoded_parts).strip()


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


_UID_RE = re.compile(rb"UID\s+(\d+)", re.IGNORECASE)
_EXISTS_RE = re.compile(r"^(\d+)\s+EXISTS", re.IGNORECASE)

# aioimaplib's _handle_responses is recursive (one frame per response line).
# Python's default recursion limit is 1000, so cap each FETCH call to well
# below that to avoid a RecursionError on large mailboxes or burst arrivals.
_FETCH_CHUNK = 200


def _parse_uids_from_fetch_lines(lines: list, min_uid: int = 0) -> list[int]:
    uids = []
    for line in lines:
        if isinstance(line, (bytes, bytearray)):
            m = _UID_RE.search(line)
            if m:
                uid_val = int(m.group(1))
                if uid_val >= min_uid:
                    uids.append(uid_val)
    return uids


async def _fetch_uids_by_seq(conn, seq_range: str) -> list[int]:
    """Fetch UIDs for a sequence-number range (non-UID FETCH)."""
    resp = await conn.fetch(seq_range, "(UID)")
    if resp.result != "OK":
        return []
    return _parse_uids_from_fetch_lines(resp.lines)


async def _fetch_uids_by_uid_range(conn, uid_from: int, uid_to: str | int) -> list[int]:
    """Fetch UIDs in a UID range, chunked to avoid recursion overflow."""
    resp = await conn.uid("FETCH", f"{uid_from}:{uid_to}", "(FLAGS)")
    if resp.result != "OK":
        return []
    return _parse_uids_from_fetch_lines(resp.lines, min_uid=uid_from)


async def poll_imap_mailbox(
    conn,
    mailbox: str,
    cursor: dict,
    backfill_count: int = 50,
) -> tuple[list[int], int, int]:
    """Return new UIDs in a mailbox since the cursor's highest_uid.

    Returns (uids, new_uidvalidity, new_highest_uid).

    On the initial poll (cursor empty or UIDVALIDITY changed), limits to the
    most recent `backfill_count` messages by sequence number so that a large
    existing inbox doesn't recurse past Python's stack limit.

    Each FETCH call is chunked to at most _FETCH_CHUNK response lines.
    The cursor is not updated here — callers persist it after deferring tasks.
    """
    resp = await conn.select(mailbox)
    if resp.result != "OK":
        raise RuntimeError(f"IMAP SELECT {mailbox!r} failed: {resp.result}")

    server_uidvalidity: int | None = None
    exists_count: int = 0
    for line in resp.lines:
        if isinstance(line, (bytes, bytearray)):
            decoded = line.decode(errors="replace")
        else:
            decoded = str(line)
        if server_uidvalidity is None:
            m = re.search(r"\[UIDVALIDITY\s+(\d+)\]", decoded, re.IGNORECASE)
            if m:
                server_uidvalidity = int(m.group(1))
        if not exists_count:
            m2 = _EXISTS_RE.search(decoded)
            if m2:
                exists_count = int(m2.group(1))

    if server_uidvalidity is None:
        raise RuntimeError(f"Could not determine UIDVALIDITY for mailbox {mailbox!r}")

    if exists_count == 0:
        return [], server_uidvalidity, cursor.get("highest_uid", 0)

    cursor_uidvalidity = cursor.get("uidvalidity")
    if cursor_uidvalidity == server_uidvalidity:
        cursor_highest_uid: int = cursor.get("highest_uid", 0)
    else:
        log.info(
            "IMAP UIDVALIDITY changed for mailbox %r (%s → %s); resetting cursor",
            mailbox,
            cursor_uidvalidity,
            server_uidvalidity,
        )
        cursor_highest_uid = 0

    if cursor_highest_uid == 0:
        # Initial or reset fetch: pull only the last backfill_count messages
        # by sequence number to avoid fetching thousands of lines at once.
        seq_start = max(1, exists_count - backfill_count + 1)
        uids = []
        for chunk_start in range(seq_start, exists_count + 1, _FETCH_CHUNK):
            chunk_end = min(chunk_start + _FETCH_CHUNK - 1, exists_count)
            uids.extend(await _fetch_uids_by_seq(conn, f"{chunk_start}:{chunk_end}"))
    else:
        # Incremental fetch: get new UIDs since cursor, chunked.
        search_from = cursor_highest_uid + 1
        uids = []
        # Fetch in chunks; use "*" for the final chunk upper bound.
        chunk_start = search_from
        while True:
            chunk_end = chunk_start + _FETCH_CHUNK - 1
            batch = await _fetch_uids_by_uid_range(conn, chunk_start, chunk_end)
            uids.extend(batch)
            if len(batch) < _FETCH_CHUNK:
                # Fewer results than chunk size means we've reached the end.
                break
            chunk_start = max(batch) + 1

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

    Body preference: the most useful readable body.
    """
    msg = email.message_from_bytes(raw_rfc822)

    subject = decode_mail_header(msg.get("Subject") or "")
    from_addr = decode_mail_header(msg.get("From") or "")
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

    body_bytes, content_type, body_source = _extract_best_body(msg)
    meta["email_body_source"] = body_source

    return AcquiredContent(
        raw_bytes=body_bytes,
        content_type=content_type,
        title=title,
        meta=meta,
    )


_PLAIN_STUB_RE = re.compile(
    r"("
    r"view (this )?(email|message) in (your )?browser|"
    r"open (this )?(email|message) in (your )?browser|"
    r"does not support html|"
    r"enable html|"
    r"html version|"
    r"this message contains html|"
    r"click here to view"
    r")",
    re.IGNORECASE,
)
_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"\s+")


def _decode_part_payload(part: Message) -> bytes | None:
    payload = part.get_payload(decode=True)
    if not payload:
        raw_payload = part.get_payload()
        if isinstance(raw_payload, str) and raw_payload:
            return raw_payload.encode("utf-8")
        return None
    charset = part.get_content_charset() or "utf-8"
    try:
        text = payload.decode(charset, errors="replace")
    except LookupError:
        text = payload.decode("utf-8", errors="replace")
    return text.encode("utf-8")


def _readability_text(body: bytes, content_type: str) -> str:
    text = body.decode("utf-8", errors="replace")
    if content_type == "text/html":
        text = _TAG_RE.sub(" ", text)
        text = html.unescape(text)
    return _WHITESPACE_RE.sub(" ", text).strip()


def _body_score(body: bytes, content_type: str) -> int:
    text = _readability_text(body, content_type)
    if not text:
        return 0
    score = len(text)
    if content_type == "text/plain" and _is_plain_stub(text):
        score = min(score, 20)
    return score


def _is_plain_stub(text: str) -> bool:
    return bool(_PLAIN_STUB_RE.search(text))


def _extract_best_body(msg: Message) -> tuple[bytes, str, str]:
    """Walk a MIME message and return (body_bytes, content_type, source).

    Strong plain text still wins, but HTML beats empty or stubby plain text.
    Attachment parts are ignored. Returns empty plain text when no body exists.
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
                payload = _decode_part_payload(part)
                if payload:
                    plain = payload
            elif ct == "text/html" and html is None:
                payload = _decode_part_payload(part)
                if payload:
                    html = payload
    else:
        ct = msg.get_content_type()
        payload = _decode_part_payload(msg)
        if payload:
            if ct == "text/plain":
                plain = payload
            elif ct == "text/html":
                html = payload

    if plain is not None and html is not None:
        plain_score = _body_score(plain, "text/plain")
        html_score = _body_score(html, "text/html")
        plain_text = _readability_text(plain, "text/plain")
        if (_is_plain_stub(plain_text) and html_score > plain_score) or html_score > max(
            plain_score * 2, plain_score + 80
        ):
            return html, "text/html", "html"
        return plain, "text/plain", "plain"
    if plain is not None:
        return plain, "text/plain", "plain"
    if html is not None:
        return html, "text/html", "html"
    return b"", "text/plain", "empty"


def extract_attachments(
    msg: Message,
    max_bytes: int = 10 * 1024 * 1024,
) -> list[tuple[bytes, str, str]]:
    """Extract ingestable attachments (PDF, DOC, DOCX) from an email message.

    Returns list of (data, filename, mime_type). Skips oversized attachments.
    """
    results = []
    for part in msg.walk():
        cd = part.get("Content-Disposition", "").lower()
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
